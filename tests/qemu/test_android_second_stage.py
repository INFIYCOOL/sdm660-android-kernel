import gzip
import hashlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if "TULIP_QEMU_FIXTURES" in os.environ:
    fixtures = Path(os.environ["TULIP_QEMU_FIXTURES"]).resolve()
    PHYSICAL = fixtures / "tulip-android.img"
    LOG = fixtures / "{}/android-first-stage.log"
else:
    archive = REPO / "handoff/tulip-7.3.6"
    PHYSICAL = archive / "images/boot-tulip-android-7.3.6-physical.img"
    LOG = archive / "logs/{}.log"
runner = runpy.run_path(str(HERE / "android_second_stage.py"))
MIB = runner["MIB"]


class ConsoleEvidence(unittest.TestCase):
    entry = "[ 95.1] init: init second stage started!"

    def mounts(self):
        lines = []
        for idx, name in enumerate(("system", "vendor", "product", "system_ext", "system_dlkm")):
            dev = f"/dev/block/dm-{idx + 3}"
            lines += [f"init: [libfs_mgr] Created logical partition {name} on device {dev}",
                      f"init: [libfs_mgr] __mount(source={dev},target=/{name},type=ext4)=0: Success"]
            if name == "system":
                lines.append("init: Switching root to '/system'")
        return lines

    def test_neither_mount_fixture_is_real_second_stage(self):
        for layout in ("physical", "logical-system"):
            with self.subTest(layout=layout):
                log = Path(str(LOG).format(layout)).read_text().splitlines()
                self.assertFalse(runner["judge"](log)[0])

    def test_entry_requires_all_prior_mounts_and_root_switch(self):
        mounts = self.mounts()
        for log in ([self.entry], [self.entry, *mounts], [l for l in mounts if "target=/vendor" not in l] + [self.entry],
                    [l for l in mounts if "Switching root" not in l] + [self.entry]):
            self.assertFalse(runner["judge"](log)[0])
        self.assertTrue(runner["judge"]([*mounts, self.entry])[0])

    def test_ratelimited_mounts_report_entry_but_fail_mount_verification(self):
        lines = [l for l in self.mounts() if "target=/vendor" not in l]
        passed, detail = runner["judge"]([*lines, self.entry])
        self.assertFalse(passed)
        self.assertIn("second-stage entry=True", detail)

    def test_property_denial_after_entry_is_visible_despite_earlier_fstab_warning(self):
        denial = "init: Unable to set property 'ro.cold_boot_done' SELinux permission check failed"
        lines = [*self.mounts(), "init: failed to find device default fstab",
                 "audit: enforcing=1 old_enforcing=0", self.entry, denial]
        passed, detail = runner["judge"](lines)
        self.assertTrue(passed)
        self.assertIn("SELinux enforcing transition=True", detail)
        self.assertIn("coldboot property denied=True", detail)
        self.assertIn(denial, detail)

    def enforcing_lines(self):
        return [*self.mounts(), "audit: type=1403 audit(1:2): lsm=selinux res=1",
                "audit: enforcing=1 old_enforcing=0", self.entry,
                'init: start_waiting_for_property("ro.cold_boot_done", "true"): already set']

    def test_sdk_storage_requires_ordered_mounts_and_clean_enforcing(self):
        meta = 'init: [libfs_mgr] __mount(source=/dev/block/by-name/metadata,target=/metadata,type=ext4)=0: Success'
        data = 'init: [libfs_mgr] __mount(source=/dev/block/dm-8,target=/data,type=ext4)=0: Success'
        action = 'init: processing action (post-fs-data) from (/system/etc/init/hw/init.rc:645)'
        base = self.enforcing_lines()
        good = [meta, *base, data, action]
        self.assertTrue(runner['judge'](good, require='storage')[0])
        named = data.replace('dm-8', 'mapper/userdata')
        self.assertTrue(runner['judge']([meta, *base, named, action], require='storage')[0])
        for lines in (good[1:], good[:-1], [*base, meta, data, action], [meta, *base, action, data],
                      [base[0], meta, *base[1:], named, action],
                      [meta, *base, data.replace('dm-8', 'mapper/vendor'), action],
                      [meta, *base, data.replace('dm-8', 'vdc'), action],
                      [meta, *base, data.replace('dm-8', 'dm-3'), action],
                      [*good, 'avc: denied { write }']):
            self.assertFalse(runner['judge'](lines, require='storage')[0])

    def user0_children(self):
        records = []
        for i, cmd in enumerate(runner['VDC_COMMANDS'], 4):
            name = f'exec {i} (/system/bin/vdc {cmd})'
            records.extend([f"init: ... started service '{name}' has pid {260+i}",
                            f"init: Service '{name}' (pid {260+i}) exited with status 0 waiting took 1.000000 seconds"])
        return records

    def test_data_mount_lifetime_limits_storage_and_user0(self):
        base = ['init: [libfs_mgr] __mount(source=/dev/block/by-name/metadata,target=/metadata,type=ext4)=0: Success',
                *self.enforcing_lines()]
        mount = 'vold: [libfs_mgr] __mount(source=/dev/block/dm-52,target=/data,type=ext4)=0: Success'
        action = 'init: processing action (post-fs-data) from (/system/etc/init/hw/init.rc:645)'
        unmount = 'EXT4-fs (dm-52): unmounting filesystem 8791fdf5-c6c2-4b37-810e-aa5531b7798b.'
        for source in ('dm-52', 'mapper/userdata'):
            active = [*base, mount.replace('dm-52', source), action, *self.user0_children()]
            for require in ('storage', 'user0'):
                with self.subTest(source=source, require=require):
                    for extra in [unmount, 'vold: [libfs_mgr] umount_retry(): unmount(/data) succeeded',
                                  mount.replace('dm-52', 'vdc1'), mount.replace('dm-52', 'dm-53')]:
                        self.assertFalse(runner['judge']([*active, extra], require=require)[0], extra)
                    self.assertTrue(runner['judge']([*active, unmount.replace('dm-52', 'dm-3')], require=require)[0])
            remount = [*active, unmount, mount, action]
            self.assertTrue(runner['judge'](remount, require='storage')[0])
            self.assertFalse(runner['judge'](remount, require='user0')[0])

    def test_userdata_kernel_evidence_requires_final_mount_of_same_filesystem(self):
        base = ['init: [libfs_mgr] __mount(source=/dev/block/by-name/metadata,target=/metadata,type=ext4)=0: Success',
                *self.enforcing_lines()]
        uuid = '8791fdf5-c6c2-4b37-810e-aa5531b7798b'
        mapped = f'EXT4-fs (dm-52): mounted filesystem {uuid} r/w with ordered data mode. Quota mode: journalled.'
        unmount = f'EXT4-fs (dm-52): unmounting filesystem {uuid}.'
        sequence = [f'EXT4-fs (vdc): mounted filesystem {uuid} ro with ordered data mode. Quota mode: journalled.',
                    'init: [libfs_mgr] __mount(source=/dev/block/vdc,target=/data,type=ext4)=0: Success',
                    f'EXT4-fs (vdc): unmounting filesystem {uuid}.',
                    'init: Calling: /system/bin/vdc cryptfs encryptFstab /dev/block/vdc /data false ext4 false 0',
                    mapped, unmount, mapped,
                    "init: Command 'mount_all /vendor/etc/fstab.ranchu --late' action=late-fs "
                    '(/vendor/etc/init/hw/init.ranchu.rc:9) took 143943ms and succeeded',
                    'init: processing action (post-fs-data) from (/system/etc/init/hw/init.rc:645)']
        passed, detail = runner['judge']([*base, *sequence], require='storage')
        self.assertTrue(passed, detail)
        self.assertIn('USERDATA_RW_UUID_CORRELATED=1', detail)
        partition = [s.replace('(vdc)', '(vdc1)').replace('/dev/block/vdc', '/dev/block/vdc1') for s in sequence]
        self.assertTrue(runner['judge']([*base, *partition], require='storage')[0])
        for i in range(4):
            mixed = partition.copy()
            mixed[i] = sequence[i]
            self.assertFalse(runner['judge']([*base, *mixed], require='storage')[0])
        for i in range(len(sequence)):
            self.assertFalse(runner['judge']([*base, *sequence[:i], *sequence[i+1:]], require='storage')[0])
        for changed in (mapped.replace('8791', '7791'), mapped.replace('dm-52', 'dm-51'),
                        mapped.replace('r/w', 'ro'), 'other: ' + mapped):
            self.assertFalse(runner['judge']([*base, *sequence[:6], changed, *sequence[7:]], require='storage')[0])
        self.assertFalse(runner['judge']([*base, *sequence, unmount], require='storage')[0])
        # A new complete mount must have its own post-fs-data and child exits.
        remounted = [*base, *sequence, unmount, *sequence[:-1]]
        passed, detail = runner['judge'](remounted, require='storage')
        self.assertFalse(passed, detail)
        self.assertIn('POST_FS_DATA_AFTER_DM_MOUNT=0', detail)
        exits = self.user0_children()
        self.assertTrue(runner['judge']([*base, *sequence, *exits], require='user0')[0])
        for source in ('dm-52', 'mapper/userdata'):
            direct = f'vold: [libfs_mgr] __mount(source=/dev/block/{source},target=/data,type=ext4)=0: Success'
            both = [*base, *partition[:-2], direct, *partition[-2:], *exits]
            self.assertTrue(runner['judge']([*both, unmount.replace('dm-52', 'dm-53')], require='user0')[0])
            for require in ('storage', 'user0'):
                self.assertFalse(runner['judge']([*both, unmount], require=require)[0])
        stale = [*base, *sequence, *exits, unmount, *sequence]
        self.assertFalse(runner['judge'](stale, require='user0')[0])
        self.assertFalse(runner['judge']([*base, *(line.replace('dm-52', 'dm-3') for line in sequence)], require='storage')[0])

    def test_vdc_storage_commands_require_child_exit_status(self):
        base = self.enforcing_lines()
        def command(name, status):
            return (f"init: Service 'exec 4 (/system/bin/vdc {name})' "
                    f"(pid 260) exited with status {status} waiting took 1.123000 seconds")
        good = [*base, command("checkpoint prepareCheckpoint", 0),
                command("keymaster earlyBootEnded", 0), command("--wait cryptfs init_user0", 0)]
        passed, detail = runner['judge'](good, require='enforcing')
        self.assertTrue(passed)
        for marker in ("PREPARE_CHECKPOINT_EXITED_ZERO=1", "EARLY_BOOT_ENDED_EXITED_ZERO=1",
                       "INIT_USER0_EXITED_ZERO=1"):
            self.assertIn(marker, detail)
        for name, marker in (("checkpoint prepareCheckpoint", "PREPARE_CHECKPOINT_EXITED_ZERO=0"),
                             ("keymaster earlyBootEnded", "EARLY_BOOT_ENDED_EXITED_ZERO=0"),
                             ("--wait cryptfs init_user0", "INIT_USER0_EXITED_ZERO=0")):
            lines = [*base, command(name, 25 if name.endswith("init_user0") else 1)]
            passed, detail = runner['judge'](lines, require='enforcing')
            self.assertTrue(passed)
            self.assertIn(marker, detail)
            self.assertIn(f"VDC_CHILD_EXIT[{name}]={25 if name.endswith('init_user0') else 1}", detail)

    def test_user0_requires_ordered_children_and_no_service_failures(self):
        base = ['init: [libfs_mgr] __mount(source=/dev/block/by-name/metadata,target=/metadata,type=ext4)=0: Success',
                *self.enforcing_lines(),
                'init: [libfs_mgr] __mount(source=/dev/block/mapper/userdata,target=/data,type=ext4)=0: Success',
                'init: processing action (post-fs-data) from (/system/etc/init/hw/init.rc:645)']
        exits = self.user0_children()
        self.assertTrue(runner['judge']([*base, *exits], require='user0')[0])
        for extra in exits:
            # An extra launch or exit before post-fs-data is still a duplicate.
            passed, detail = runner['judge']([*base[:-1], extra, base[-1], *exits], require='user0')
            self.assertFalse(passed, detail)
        for log in ([*base, *reversed(exits)], [*exits, *base], [*base, *exits[1:]],
                    [*base, *exits[:-1], "init: Command 'init_user0' action=post-fs-data took 1555ms and succeeded"],
                    [*base, *exits[:-1], 'other: ' + exits[-1]], [*base, *exits, 'avc: denied { open }']):
            self.assertFalse(runner['judge'](log, require='user0')[0])
        for failure in ('vold: keystore2 Communication with Keystore earlyBootEnded failed error: -129',
                        'vold: keystore2 Keystore earlyBootEnded returned service specific error: 4',
                        'vold: Unable to connect to keystore2 maintenance service for earlyBootEnded',
                        "init: Service 'keystore2' (pid 248) received signal 6",
                        'init: Failure (reboot suppressed): init_user0_failed',
                        'vdc: Command: cryptfs enablefilecrypto Failed: Status(-8, EX_SERVICE_SPECIFIC)',
                        exits[-1].replace('exited with status 0', 'received signal 6'),
                        exits[-1].replace('status 0', 'status 25')):
            log = [*base, *exits[:2], failure, *exits[2:]]
            passed, detail = runner['judge'](log, require='user0')
            self.assertFalse(passed, detail)
            self.assertIn('First storage service failure: ' + failure, detail)
            self.assertTrue(runner['judge'](log, require='storage')[0])

    def test_user0_pairs_each_synchronous_launch_with_its_exit(self):
        base = ['init: [libfs_mgr] __mount(source=/dev/block/by-name/metadata,target=/metadata,type=ext4)=0: Success',
                *self.enforcing_lines(),
                'init: [libfs_mgr] __mount(source=/dev/block/mapper/userdata,target=/data,type=ext4)=0: Success',
                'init: processing action (post-fs-data) from (/system/etc/init/hw/init.rc:645)']
        children = self.user0_children()
        for i in range(0, len(children), 2):
            start, end = children[i:i+2]
            for pair in ([end], [end, start], [start, start, end], [start, end, start],
                         [start, end.replace('pid 26', 'pid 56')], [start, end.replace('exec ', 'exec 1')],
                         [start, end.replace('waiting took', 'oneshot service took') + ' in background'],
                         [start, f"init: ... started service 'other' has pid {264+i//2}", end]):
                with self.subTest(pair=pair):
                    log = [*base, *children[:i], *pair, *children[i+2:]]
                    self.assertFalse(runner['judge'](log, require='user0')[0])
        unrelated = "init: Service 'other' (pid 501) exited with status 0"
        self.assertTrue(runner['judge']([*base, *children[:-1], unrelated, children[-1]], require='user0')[0])

    def test_binder_and_apex_activity_do_not_imply_framework_ready(self):
        log = [*self.enforcing_lines(),
               '[ 317.269377] servicemanager: Caller(pid=239,uid=0,sid=u:r:vold:s0) Found '
               'android.system.vold.IVold/default in framework VINTF manifest.',
               'init: start_waiting_for_property("apexd.status", "activated"): already set',
               "init: Wait for property 'servicemanager.ready=true' took ",
               "other: init: ... started service 'zygote' has pid 161",
               'init: processing action (sys.boot_completed=1) failed']
        passed, detail = runner['judge'](log, require='framework')
        self.assertFalse(passed)
        for marker in ('SERVICE_MANAGER_BINDER_ACTIVITY=1', 'APEX_ACTIVATION_ACKNOWLEDGED=1',
                       'SERVICE_MANAGER_READY=0', 'ZYGOTE_STARTED=0', 'SYS_BOOT_COMPLETED=0'):
            self.assertIn(marker, detail)

    def test_sdk_uses_present_vendor_hardware_with_first_stage_suffix(self):
        selected = runner["sdk_boot_args"]({"/etc/init/hw/init.ranchu.rc"})
        self.assertIn("androidboot.hardware=ranchu", selected)
        self.assertIn("androidboot.fstab_suffix=tulip", selected)
        self.assertIn("androidboot.hardware=tulip", runner["sdk_boot_args"](set()))

    def test_sdk_normal_apex_progress_is_not_bootstrap_or_completion(self):
        records = ['apexd: Processing compressed APEX /system/apex/sample.capex',
                   'apexd: Successfully mounted package /data/apex/sample.apex on /apex/sample@1 duration=23',
                   'apexd: Activated 23 packages.', 'apexd: OnStart done, duration=99',
                   'apexd: Marking APEXd as activated']
        markers = ('APEX_NORMAL_DECOMPRESSION_ATTEMPTS', 'APEX_NORMAL_PACKAGE_MOUNTS',
                   'APEX_NORMAL_ACTIVATION_REPORTED', 'APEX_NORMAL_ONSTART_DONE',
                   'APEX_NORMAL_MARKED_ACTIVATED')
        for i, record in enumerate(records):
            _, detail = runner['judge']([*self.enforcing_lines(), record])
            for j, marker in enumerate(markers):
                self.assertIn(f'{marker}={int(i == j)}\n', detail)
            self.assertIn('APEX_ACTIVATION_ACKNOWLEDGED=0', detail)
            for changed in (record.replace('apexd:', 'apexd-bootstrap:'),
                            record.replace('apexd:', 'apexd-snapshotde:'),
                            'other: ' + record, record + ' failed'):
                _, detail = runner['judge']([*self.enforcing_lines(), changed])
                self.assertIn(f'{markers[i]}=0\n', detail)

    def test_sdk_property_barriers_are_independent_and_complete(self):
        properties = {('apexd.status', 'activated'): 'APEX_ACTIVATION_ACKNOWLEDGED',
                      **runner['SDKProgress'].properties}
        for (key, value), marker in properties.items():
            record = f'init: start_waiting_for_property("{key}", "{value}"): already set'
            for positive in (record, f"init: Wait for property '{key}={value}' took 0ms",
                             f'init: processing action ({key}={value}) from (/init.rc:9)'):
                _, detail = runner['judge']([*self.enforcing_lines(), positive])
                for other in properties.values():
                    self.assertIn(f'{other}={int(other == marker)}\n', detail)
                self.assertIn('USERDATA_MOUNTED_VIA_DM=0', detail)
            for negative in ('other: ' + record, record + ' failed',
                             f"init: Wait for property '{key}={value}' took ",
                             f"init: Command 'wait_for_prop {key} {value}' action=post-fs-data took 1ms and succeeded"):
                _, detail = runner['judge']([*self.enforcing_lines(), negative])
                self.assertIn(f'{marker}=0\n', detail)

    def test_odsign_stop_request_requires_same_executable_pid_and_order(self):
        start = "init: ... started service 'odsign' has pid 446"
        stop = "init: Control message: Processed ctl.stop for 'odsign' from pid: 446 (/system/bin/odsign)"
        signal = "init: Service 'odsign' (pid 446) received signal 9"
        for records, expected in [([start, stop, signal], 1), ([start, signal, stop], 0),
                                  ([start, stop.replace('446', '447'), signal], 0),
                                  ([start, stop.replace('/odsign', '/other'), signal], 0),
                                  ([start, stop, signal.replace('446', '447')], 0),
                                  ([stop, signal], 0), ([start, stop, signal[:-1] + '6'], 0)]:
            _, detail = runner['judge']([*self.enforcing_lines(), *records,
                                         'apexd-snapshotde: Marking APEXd as ready'])
            self.assertIn(f'ODSIGN_SELF_STOP_SIGNAL_9={expected}\n', detail)
            self.assertIn('ODSIGN_EXITED_ZERO=0', detail)
            self.assertIn('APEX_SNAPSHOTDE_MARKED_READY=1', detail)
            self.assertIn('APEX_READY_ACKNOWLEDGED=0', detail)

    def test_sdk_services_keep_individual_exit_identity_and_status(self):
        tracker = runner['SDKProgress']()
        services = {**tracker.services,
                    'exec 1 (/system/bin/modprobe -a -d /system/lib/modules zram.ko)': 'ZRAM_MODPROBE'}
        records = []
        for i, (service, label) in enumerate(services.items(), 1):
            records += [f"init: ... started service '{service}' has pid {100+i}",
                        f"init: Service '{service}' (pid {100+i}) exited with status 0 waiting took 1.000000 seconds"]
        _, detail = runner['judge']([*self.enforcing_lines(), *records])
        for i, (service, label) in enumerate(services.items(), 1):
            self.assertIn(f'{label}_EXITED_ZERO=1', detail)
            self.assertIn(f'SDK_SERVICE_EXIT[{label}][1]=service={service};pid={100+i};status=0;matched_start=1', detail)
        records += ["init: ... started service 'odsign' has pid 301",
                    "init: Service 'odsign' (pid 301) received signal 9",
                    "init: ... started service 'odsign' has pid 302",
                    "init: Service 'odsign' (pid 302) exited with status 0"]
        _, detail = runner['judge']([*self.enforcing_lines(), *records])
        for marker in ('ODSIGN_START_COUNT=3', 'ODSIGN_EXIT_COUNT=3', 'ODSIGN_EXITED_ZERO=0',
                       'ODSIGN_EXIT_FAILURE=1', 'ODSIGN_UNMATCHED_EXIT=0', 'APEX_SNAPSHOTDE_EXITED_ZERO=1'):
            self.assertIn(marker, detail)
        self.assertIn('SDK_SERVICE_EXIT[ODSIGN][2]=service=odsign;pid=301;status=signal-9;matched_start=1', detail)
        self.assertIn('SDK_SERVICE_EXIT[ODSIGN][3]=service=odsign;pid=302;status=0;matched_start=1', detail)

    def test_sdk_service_launch_is_not_exit_and_unpaired_exit_is_not_success(self):
        start = "init: ... started service 'apexd-snapshotde' has pid 357"
        exit = "init: Service 'apexd-snapshotde' (pid 357) exited with status 0 waiting took 14.262000 seconds"
        for records in ([start], [exit], [exit, start], [start.replace('357', '358'), exit],
                        [start, exit, exit], [start, exit, start.replace('357', '358')]):
            _, detail = runner['judge']([*self.enforcing_lines(), *records])
            self.assertIn('APEX_SNAPSHOTDE_EXITED_ZERO=0', detail)
        for negative in (start.replace('apexd-snapshotde', 'apexd-snapshotde-other'),
                         "init: starting service 'apexd-snapshotde'...", 'other: ' + start,
                         exit + ' failed', 'other: ' + exit, exit.replace('357', '0')):
            _, detail = runner['judge']([*self.enforcing_lines(), negative])
            self.assertIn('APEX_SNAPSHOTDE_START_COUNT=0', detail)
            self.assertIn('APEX_SNAPSHOTDE_EXIT_COUNT=0', detail)
        _, detail = runner['judge']([start, exit, *self.enforcing_lines()])
        self.assertIn('APEX_SNAPSHOTDE_START_COUNT=0', detail)
        self.assertIn('APEX_SNAPSHOTDE_EXIT_COUNT=0', detail)

    def test_sdk_zram_command_and_loader_failures_do_not_replace_storage_gate(self):
        base = ['init: [libfs_mgr] __mount(source=/dev/block/by-name/metadata,target=/metadata,type=ext4)=0: Success',
                *self.enforcing_lines(),
                'init: [libfs_mgr] __mount(source=/dev/block/mapper/userdata,target=/data,type=ext4)=0: Success',
                'init: processing action (post-fs-data) from (/system/etc/init/hw/init.rc:645)']
        zram = 'exec 1 (/system/bin/modprobe -a -d /system/lib/modules zram.ko)'
        records = [f"init: ... started service '{zram}' has pid 216",
                   f"init: Service '{zram}' (pid 216) exited with status 1 waiting took 10.972000 seconds",
                   "init: ... started service 'vendor.dlkm_loader' has pid 215",
                   "init: Service 'vendor.dlkm_loader' (pid 215) received signal 6 oneshot service took 39.566002 seconds in background",
                   'apexd: Failed to process compressed APEX: synthetic error']
        passed, detail = runner['judge']([*base, *records], require='storage')
        self.assertTrue(passed, detail)
        self.assertNotIn('First storage service failure:', detail)
        for marker in ('ZRAM_MODPROBE_EXIT_FAILURE=1', 'VENDOR_DLKM_LOADER_EXIT_FAILURE=1',
                       'APEX_NORMAL_ACTIVATION_ERRORS=1', 'APEX_NORMAL_EXIT_FAILURE=0'):
            self.assertIn(marker, detail)
        # Other modprobes and a vdc with the same exec number are not zram.
        for changed in (zram.replace('zram.ko', 'loop.ko'), zram.replace(' -a', ''),
                        'exec 1 (/system/bin/vdc checkpoint prepareCheckpoint)'):
            _, detail = runner['judge']([*base, *(r.replace(zram, changed) for r in records[:2])])
            self.assertIn('ZRAM_MODPROBE_EXIT_COUNT=0', detail)

    def test_sdk_progress_does_not_attribute_other_services_exit(self):
        records = ["init: ... started service 'apexd' has pid 100",
                   "init: Service 'apexd-snapshotde' (pid 100) exited with status 0",
                   "init: Service 'odsign' (pid 100) received signal 9"]
        _, detail = runner['judge']([*self.enforcing_lines(), *records])
        for marker in ('APEX_NORMAL_EXIT_COUNT=0', 'APEX_SNAPSHOTDE_UNMATCHED_EXIT=1',
                       'APEX_SNAPSHOTDE_EXITED_ZERO=0', 'ODSIGN_EXIT_FAILURE=1', 'ODSIGN_UNMATCHED_EXIT=1'):
            self.assertIn(marker, detail)

    def test_graphics_restarts_need_matching_service_and_pid(self):
        records = ["init: ... started service 'surfaceflinger' has pid 539",
                   "init: Service 'vendor.sensors-hal-multihal' (pid 539) received signal 6",
                   "init: Service 'surfaceflinger' (pid 539) received signal 6",
                   "init: Service 'surfaceflinger' (pid 539) received signal 6",
                   "init: ... started service 'surfaceflinger' has pid 602",
                   "init: Service 'surfaceflinger' (pid 602) received signal 6",
                   "init: ... started service 'zygote' has pid 644",
                   "init: Service 'zygote' (pid 644) received signal 9"]
        passed, detail = runner['judge']([*self.enforcing_lines(), *records], require='framework')
        self.assertFalse(passed)
        for marker in ('SURFACEFLINGER_SIGABRT_COUNT=2', 'SURFACEFLINGER_UNMATCHED_EXIT=1',
                       'SENSORS_MULTIHAL_SIGABRT_COUNT=0', 'PRIMARY_ZYGOTE_START_COUNT=1',
                       'PRIMARY_ZYGOTE_SIGABRT_COUNT=0', 'ZYGOTE_PID_CURRENT=0'):
            self.assertIn(marker, detail)

    def test_sdk_logcat_hvc_order_and_output(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix='hvc,') as temp:
            path = Path(temp) / 'logcat.txt'
            args = runner['sdk_logcat_args'](path)
            ports = [arg for arg in args if arg.startswith('virtconsole,')]
            self.assertEqual(ports, ['virtconsole,bus=logserial.0,nr=0,chardev=hvc0sink',
                                     'virtconsole,bus=logserial.0,nr=1,chardev=sdklog'])
            self.assertIn(f"file,id=sdklog,path={str(path).replace(',', ',,')},append=off", args)
            path.symlink_to('absent')
            with self.assertRaisesRegex(ValueError, 'Refusing to overwrite'):
                runner['sdk_logcat_args'](path)

    def test_enforcing_requires_policy_mode_and_clean_console(self):
        lines = self.enforcing_lines()
        self.assertTrue(runner["judge"](lines, require="enforcing")[0])
        waited = [*lines[:-1], "init: Wait for property 'ro.cold_boot_done=true' took 230ms"]
        self.assertTrue(runner["judge"](waited, require="enforcing")[0])
        for log in (lines[:-4] + lines[-3:], lines[:-3] + lines[-2:], lines[:-1],
                    [*lines[:-1], "init: processing action (wait_for_coldboot_done)"],
                    [*lines, "audit: enforcing=0 old_enforcing=1"],
                    [*lines, "init: SELinux permission check failed"],
                    [*lines, "avc:  denied { open } tclass=file"],
                    [*lines, "avc: denied { set } property=ro.cold_boot_done tclass=property_service"]):
            passed, detail = runner["judge"](log, require="enforcing")
            self.assertFalse(passed, detail)
            self.assertIn("SECOND_STAGE_ENTERED=1", detail)

    def test_coldboot_denial_after_gsid_and_later_wait(self):
        lines = [*self.enforcing_lines()[:-1],
                 "init: Unable to set property 'ro.gsid.image_running' SELinux permission check failed",
                 "audit: avc: denied { set } for property=ro.cold_boot_done "
                 "scontext=u:r:ueventd:s0 tcontext=u:object_r:cold_boot_done_prop:s0 "
                 "tclass=property_service permissive=0",
                 "ueventd: Coldboot took 38.71 seconds",
                 "init: processing action (wait_for_coldboot_done) from (<Builtin Action>:0)"]
        passed, detail = runner["judge"](lines, require="enforcing")
        self.assertFalse(passed)
        for marker in ("COLDBOOT_SET_DENIED=1", "COLDBOOT_WAIT_ACTION=1", "COLDBOOT_ACKNOWLEDGED=0"):
            self.assertIn(marker, detail)
        self.assertFalse(runner["judge"]([*lines, self.enforcing_lines()[-1]], require="enforcing")[0])

    def test_coldboot_requires_complete_init_acknowledgement(self):
        lines = self.enforcing_lines()[:-1]
        for record in ("ueventd: Coldboot took 1 seconds", "init: Wait for property 'ro.cold_boot_done=true' took ",
                       "other: init: processing action (ro.cold_boot_done=true)",
                       self.enforcing_lines()[-1] + " failed"):
            self.assertFalse(runner["judge"]([*lines, record], require="enforcing")[0])
        for record in ("[ 22.123] init: Wait for property 'ro.cold_boot_done=true' took 15ms",
                       "<6>[ 22.123][ T1] init: processing action (ro.cold_boot_done=true) from (/init.rc:7)"):
            self.assertTrue(runner["judge"]([*lines, record], require="enforcing")[0])
        other = "avc: denied { set } property=ro.cold_boot_done.other tclass=property_service"
        passed, detail = runner["judge"]([*lines, other], require="enforcing")
        self.assertFalse(passed)
        self.assertIn("COLDBOOT_SET_DENIED=0", detail)

    def test_framework_needs_positive_evidence_after_entry(self):
        proof = ["init: processing action (servicemanager.ready=true) from (/system/etc/init/hw/init.rc:1)",
                 "init: ... started service 'zygote' has pid 161",
                 "init: processing action (sys.boot_completed=1) from (/system/etc/init/hw/init.rc:2)"]
        lines = self.enforcing_lines()
        self.assertTrue(runner["judge"]([*lines, *proof], require="framework")[0])
        for log in ([*proof, *lines], [*lines, "init: starting service 'zygote'..."],
                    [*lines, *proof, "Kernel panic"], *([*lines, *proof[:i], *proof[i+1:]] for i in range(3))):
            self.assertFalse(runner["judge"](log, require="framework")[0])

    manager = "init: ... started service 'servicemanager' has pid 227"
    banner = 'servicemanager: Starting sm instance on /dev/binder'
    checkpoint = 'exec 2 (/system/bin/vdc checkpoint markBootAttempt)'
    child = f"init: ... started service '{checkpoint}' has pid 244"
    reply = f"init: Service '{checkpoint}' (pid 244) exited with status 0 waiting took 16.224001 seconds"
    lookup = [manager, banner, child, reply]
    boot = ["init: ... started service 'zygote' has pid 301",
            'init: processing action (sys.boot_completed=1) from (/system/etc/init/hw/init.rc:1227)']

    def framework(self, records, sha=runner['SDK_SYSTEM_SHA256'], physical=False):
        base = self.enforcing_lines()
        if physical:
            base = [line.replace('/dev/block/dm-3', '/dev/block/by-name/system')
                    .replace('/dev/block/dm-4', '/dev/block/by-name/vendor') for line in base]
        return runner['judge']([*base, *records, *self.boot], physical=physical,
                               require='framework', sdk_sha256=sha)

    def test_sdk_framework_requires_known_image_and_successful_lookup(self):
        records = [f'<6>[ {i}.01][ T1] {line}' for i, line in enumerate(self.lookup, 100)]
        passed, detail = self.framework(records)
        self.assertTrue(passed, detail)
        for marker in ('SERVICE_MANAGER_READY=1', 'SERVICE_MANAGER_PROPERTY_ACKNOWLEDGED=0',
                       'SERVICE_MANAGER_ROUNDTRIP_CONFIRMED=1', 'SERVICE_MANAGER_BINDER_ACTIVITY=0'):
            self.assertIn(marker, detail)
        for sha in (None, '0' * 64):
            self.assertFalse(self.framework(records, sha)[0])
        passed, detail = self.framework(records, physical=True)
        self.assertFalse(passed)
        self.assertIn('FIRST_STAGE_MOUNTS_PASS=1', detail)
        self.assertNotIn('SERVICE_MANAGER_ROUNDTRIP_CONFIRMED', detail)
        self.assertTrue(self.framework(["init: Wait for property 'servicemanager.ready=true' took 1ms"],
                                       physical=True)[0])
        base = [*self.enforcing_lines(), *records]
        for lines in (base + self.boot[1:], base + self.boot[:1], [*records, *self.enforcing_lines(), *self.boot],
                      [*base, *self.boot, 'Kernel panic'], [*base, *self.boot, 'avc: denied { read }'],
                      [*base, *self.boot, 'audit: enforcing=0 old_enforcing=1'],
                      [*base, *self.boot, "init: Service 'keystore2' (pid 248) received signal 6"]):
            self.assertFalse(runner['judge'](lines, require='framework', sdk_sha256=runner['SDK_SYSTEM_SHA256'])[0])

    def test_framework_rejects_starts_requests_and_mismatched_replies(self):
        missing = [self.lookup[:i] + self.lookup[i+1:] for i in range(len(self.lookup))]
        requests = ["init: starting service 'servicemanager'...",
                    "init: Command 'start servicemanager' action=init took 1ms and succeeded",
                    self.manager, self.banner,
                    'servicemanager: Caller(pid=243,uid=0,sid=u:r:vold:s0) Found '
                    'android.system.vold.IVold/default in framework VINTF manifest.',
                    'servicemanager: Trying to start a lazy AIDL service vold',
                    'ServiceManager: Waiting for service vold...', self.child,
                    f"init: SVC_EXEC service '{self.checkpoint}' pid 244 (uid 1000 gid 1000+0 context default) started; waiting...",
                    "init: Command 'exec - system system -- /system/bin/vdc checkpoint markBootAttempt' "
                    'action=post-fs (/system/etc/init/hw/init.rc:540) took 3380ms and succeeded']
        invalid = [self.reply.replace('244', '245'), self.reply.replace('exec 2', 'exec 3'),
                   self.reply.replace('status 0', 'status 25'), self.reply.replace('exited with status 0', 'received signal 9'),
                   self.reply.split(' waiting')[0], self.reply + ' failed', 'other: ' + self.reply]
        cases = [*missing, requests, [self.manager, self.banner, self.reply, self.child],
                 *[[*self.lookup[:-1], record] for record in invalid],
                 *[[line.replace(old, new) for line in self.lookup] for old, new in (
                     ('servicemanager', 'hwservicemanager'), ('servicemanager', 'vndservicemanager'),
                     ('/dev/binder', '/dev/vndbinder'), ('checkpoint markBootAttempt', 'keymaster earlyBootEnded'),
                     ('244', '227'), ('244', '0'))]]
        for records in cases:
            with self.subTest(records=records):
                passed, detail = self.framework(records)
                self.assertFalse(passed, detail)
                self.assertIn('SERVICE_MANAGER_READY=0', detail)

    def test_framework_discards_stale_manager_and_child_evidence(self):
        ack = 'init: start_waiting_for_property("servicemanager.ready", "true"): already set'
        restart = self.manager.replace('227', '290')
        for boundary in (restart, self.banner, "init: starting service 'servicemanager'...",
                         "init: Service 'servicemanager' (pid 227) received signal 9",
                         "init: Service 'servicemanager' (pid 227) exited with status 0",
                         "init: ... started service 'other' has pid 227",
                         'servicemanager: Failed to set servicemanager ready property',
                         'init: processing action (servicemanager.ready=false)', self.entry,
                         'init: init first stage started!'):
            with self.subTest(boundary=boundary):
                self.assertFalse(self.framework([*self.lookup, boundary])[0])
                self.assertFalse(self.framework([*self.lookup[:-1], boundary, self.reply])[0])
                self.assertFalse(self.framework([self.manager, self.banner, ack, boundary])[0])
        for event in (self.child, self.reply.replace('status 0', 'status 1'),
                      self.reply.replace('exec 2', 'exec 3'), self.reply.replace('244', '245'),
                      'vdc: Failed to obtain vold Binder', 'vdc: Command: checkpoint markBootAttempt Failed: error',
                      "init: ... started service 'other' has pid 244", "init: Service 'other' (pid 244) received signal 6",
                      '[ 1.0] timestamp discontinuity'):
            with self.subTest(event=event):
                self.assertFalse(self.framework([*self.lookup[:-1], event, self.reply])[0])
        new = [restart, self.banner, self.child.replace('244', '299'), self.reply.replace('244', '299')]
        self.assertTrue(self.framework([*self.lookup, *new])[0])
        self.assertFalse(runner['judge']([*self.enforcing_lines(), *self.lookup, *self.boot, *new],
                                        require='framework', sdk_sha256=runner['SDK_SYSTEM_SHA256'])[0])

    def test_framework_requires_completion_with_current_zygote(self):
        start, done = self.boot
        died = "init: Service 'zygote' (pid 301) received signal 6"
        restart = start.replace('301', '315')
        request = "init: starting service 'zygote'..."
        base = [*self.enforcing_lines(), *self.lookup]

        def check(tail):
            return runner['judge']([*base, *tail], require='framework',
                                   sdk_sha256=runner['SDK_SYSTEM_SHA256'])

        for tail in ([done, start], [start, died, done], [start, done, died],
                     [start, done, restart], [start, done, died, restart],
                     [start, done, request], [start, done, done.replace('=1)', '=0)')],
                     [start, done, "init: Sending signal 9 to service 'zygote' (pid 301) process group..."],
                     [start, done, "init: ... started service 'other' has pid 301"],
                     [start, died.replace('received signal 6', 'exited with status 0'), done]):
            with self.subTest(tail=tail):
                passed, detail = check(tail)
                self.assertFalse(passed, detail)
                self.assertIn('SYS_BOOT_COMPLETED=1', detail)
                self.assertIn('ZYGOTE_STARTED=1', detail)
        for tail in ([start, died, restart, done], [start, request, restart, done],
                     [start, restart, died, done], [start, done, died.replace('301', '303')]):
            self.assertTrue(check(tail)[0], tail)
        ack = 'init: processing action (servicemanager.ready=true)'
        self.assertFalse(runner['judge']([*self.enforcing_lines(), start, done, ack], require='framework')[0])

    def test_wrong_mapper_cannot_satisfy_a_mount(self):
        log = [l.replace("source=/dev/block/dm-4,target=/vendor", "source=/dev/block/dm-3,target=/vendor") for l in self.mounts()]
        self.assertFalse(runner["judge"]([*log, self.entry])[0])

    def test_first_stage_failure_before_root_switch_is_reported(self):
        error = "init: Could not read logical partition metadata from /dev/block/by-name/super"
        passed, detail = runner["judge"]([error, "init: Failed to mount required partitions early"])
        self.assertFalse(passed)
        self.assertIn(error, detail)

    def test_diagnostics_survive_a_panic(self):
        error = "init: Failed to load SELinux policy"
        passed, detail = runner["judge"]([*self.mounts(), error, "Kernel panic - not syncing"])
        self.assertFalse(passed)
        self.assertIn(error, detail)
        self.assertIn("Kernel panic", detail)
        self.assertFalse(runner["judge"]([*self.mounts(), self.entry, "Kernel panic"])[0])


class PartitionMetadata(unittest.TestCase):
    def test_mixed_metadata_has_only_system_inside_the_first_gpt_partition(self):
        metadata = gzip.decompress((HERE / "lp-metadata-mixed.gz").read_bytes())
        disk = io.BytesIO(bytes(MIB) + metadata)
        self.assertEqual(runner["linear_extents"](disk, MIB, 26 * MIB),
                         {"system": (2 * MIB, 24 * MIB)})

    def test_real_lpmake_fixture_with_disk_offset(self):
        fixture = gzip.decompress((HERE / "lp-metadata.gz").read_bytes())
        disk = io.BytesIO(bytes(MIB) + fixture)
        self.assertEqual(runner["linear_extents"](disk, MIB, 52 * MIB),
                         {"system": (2 * MIB, 24 * MIB), "vendor": (26 * MIB, 24 * MIB)})

    def test_reject_corrupt_or_out_of_bounds_metadata(self):
        fixture = gzip.decompress((HERE / "lp-metadata.gz").read_bytes())
        for offset in (4096 + 8, 12288 + 12, 12288 + 128):
            with self.subTest(offset=offset):
                damaged = bytearray(fixture)
                damaged[offset] ^= 1
                with self.assertRaises(ValueError):
                    runner["linear_extents"](io.BytesIO(damaged), 0, 52 * MIB)
        with self.assertRaisesRegex(ValueError, "extent"):
            runner["linear_extents"](io.BytesIO(fixture), 0, MIB)

    def test_fstab_covers_sdk_partitions_without_userdata(self):
        entries = [line.split() for line in (HERE / "fstab.sdk-super").read_text().splitlines()]
        for name, target, kind, opts, flags in entries:
            self.assertEqual(target, f"/{name}")
            self.assertIn("ro", opts.split(","))
            self.assertEqual(set(flags.split(",")), {"wait", "logical", "first_stage_mount"})
        self.assertEqual({(e[0], e[2]) for e in entries},
                         {(name, kind) for name in runner["PARTITIONS"] for kind in ("ext4", "erofs")})


class ImageInspection(unittest.TestCase):
    def setUp(self):
        out = REPO / "out"
        out.mkdir(exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=out)
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)

    def test_recovery_retrofit_uses_five_mapped_volumes(self):
        image = REPO / "handoff/tulip-7.3.8/bf04c97/boot-tulip-shenchao-7.3.8-bf04c97-retrofit.img"
        ramdisk = self.work / "retrofit.gz"
        args = runner["extract_ramdisk"](image, ramdisk)
        self.assertIn("androidboot.super_partition=system", args)
        data = subprocess.check_output(["bsdtar", "-xOf", ramdisk, "first_stage_ramdisk/fstab.tulip"])
        rows = [line.split() for line in data.decode().splitlines() if line.strip()]
        expected = []
        for name in ("system", "system_ext", "product", "vendor", "odm"):
            for fs, opts in (("ext4", "ro,barrier=1"), ("erofs", "ro")):
                expected.append([name, "/" + name, fs, opts, "wait,logical,first_stage_mount"])
        expected.append(["/dev/block/by-name/logdump", "/metadata", "ext4",
                         "ro,nosuid,nodev,noatime,noload", "wait,first_stage_mount"])
        self.assertEqual(rows, expected)
        source = (REPO / "android/device/generic/sdm660/tulip/fstab.retrofit").read_text()
        self.assertEqual(rows, [line.split() for line in source.splitlines() if line and not line.startswith("#")])

    def test_qcom_serial_selects_vendor_after_tulip_first_stage(self):
        images = REPO / "handoff/tulip-7.3.8/bf04c97"
        before = self.work / "before.gz"
        after = self.work / "after.gz"
        old = runner["extract_ramdisk"](images / "boot-tulip-retrofit-serial.img", before)
        args = runner["extract_ramdisk"](images / "boot-tulip-qcom-serial.img", after)
        self.assertEqual(set(old) - set(args), {"androidboot.hardware=tulip"})
        self.assertEqual(set(args) - set(old),
                         {"androidboot.hardware=qcom", "androidboot.fstab_suffix=tulip"})
        for path in ("first_stage_ramdisk/fstab.tulip", "init.aosp"):
            self.assertEqual(subprocess.check_output(["bsdtar", "-xOf", before, path]),
                             subprocess.check_output(["bsdtar", "-xOf", after, path]))
        launcher = subprocess.check_output(["bsdtar", "-xOf", after, "init"])
        self.assertIn(b"/sys/block/mmcblk0/force_ro", launcher)
        self.assertIn(b"block/platform/soc/c0c4000.sdhci", launcher)

    def test_ramdisk_contains_pinned_aosp_init(self):
        ramdisk = self.work / "ramdisk.gz"
        runner["extract_ramdisk"](PHYSICAL, ramdisk)
        init = subprocess.check_output(["bsdtar", "-xOf", ramdisk, "init"])
        self.assertEqual(hashlib.sha256(init).hexdigest(), "791508ed71b84ee8869417ee751966d3bf337ec6a2b99cd34f1d34cc3ec6119b")

    def test_read_only_ext4_slice_and_lookup_miss(self):
        root = self.work / "root"
        (root / "system/bin").mkdir(parents=True)
        (root / "system/bin/init").write_text("filesystem lookup fixture")
        fs = self.work / "test.ext4"
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-b", "1024", "-d", root, fs, "8192"], check=True)
        disk = self.work / "test.disk"
        payload = bytes(MIB) + fs.read_bytes()
        disk.write_bytes(payload)
        area = MIB, fs.stat().st_size
        runner["check_files"](disk, area, self.work, [("/absent", "/system/bin/init")])
        with self.assertRaisesRegex(ValueError, "missing|lacks"):
            runner["check_files"](disk, area, self.work, [("/missing",)])
        self.assertEqual(disk.read_bytes(), payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
