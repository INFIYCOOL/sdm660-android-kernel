"""Probe Android second-stage init on either the SDK control disk or a physical Tulip build."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import tempfile
from uuid import UUID


MIB = 1 << 20
PARTITIONS = {"system", "vendor", "system_ext", "product", "system_dlkm"}


def read_at(stream, offset, size):
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise ValueError(f"Truncated image at offset {offset}")
    return data


def extract_ramdisk(image, dest):
    with image.open("rb") as src:
        header = read_at(src, 0, 1632)
        kernel, _, size, _, _, _, _, page, version = struct.unpack_from("<9I", header, 8)
        if header[:8] != b"ANDROID!" or version != 0 or page != 4096 or not (0 < size <= 64 * MIB):
            raise ValueError("Expected a Tulip v0 boot image with 4096-byte pages")
        data = read_at(src, page + (kernel + page - 1) // page * page, size)
    if not data.startswith(b"\x1f\x8b"):
        raise ValueError("Expected a gzip Tulip ramdisk")
    dest.write_bytes(data)
    cmdline = header[64:576].split(b"\0", 1)[0] + header[608:1632].split(b"\0", 1)[0]
    return cmdline.decode().split()


def linear_extents(stream, base, length):
    # The pinned SDK uses slot 0, liblp v10.0, one super device and one linear extent per image.
    geometry = read_at(stream, base + 4096, 52)
    magic, size = struct.unpack_from("<II", geometry)
    if (magic, size) != (0x616C4467, 52) or hashlib.sha256(geometry[:8] + bytes(32) + geometry[40:]).digest() != geometry[8:40]:
        raise ValueError("Invalid liblp geometry")
    slot_size, slots, _ = struct.unpack_from("<III", geometry, 40)
    if not slots or not 128 <= slot_size <= MIB or 12288 + slot_size > length:
        raise ValueError("Invalid liblp metadata slot size")
    header = read_at(stream, base + 12288, 128)
    if struct.unpack_from("<IHHI", header) != (0x414C5030, 10, 0, 128):
        raise ValueError("Expected a primary liblp v10.0 header")
    if hashlib.sha256(header[:12] + bytes(32) + header[44:]).digest() != header[12:44]:
        raise ValueError("Invalid liblp header checksum")
    table_size = struct.unpack_from("<I", header, 44)[0]
    if table_size > slot_size - len(header):
        raise ValueError("Invalid liblp table size")
    tables = read_at(stream, base + 12288 + len(header), table_size)
    if hashlib.sha256(tables).digest() != header[48:80]:
        raise ValueError("Invalid liblp tables checksum")

    def table(descriptor, expected_stride):
        start, count, stride = struct.unpack_from("<III", header, descriptor)
        if stride != expected_stride or start + count * stride > len(tables):
            raise ValueError("Invalid liblp table descriptor")
        return [tables[i:i + stride] for i in range(start, start + count * stride, stride)]

    extents = table(92, 24)
    result = {}
    for partition in table(80, 52):
        name = partition[:36].split(b"\0", 1)[0].decode("ascii")
        first, count = struct.unpack_from("<II", partition, 40)
        if name in result or count != 1 or first >= len(extents):
            raise ValueError(f"Unsupported extent layout for {name}")
        sectors, kind, sector, device = struct.unpack("<QIQI", extents[first])
        if kind or device or not sectors or (sector + sectors) * 512 > length:
            raise ValueError(f"Invalid linear extent for {name}")
        result[name] = (base + sector * 512, sectors * 512)
    return result


def sdk_layout(image):
    table = json.loads(subprocess.check_output(["sfdisk", "--json", image]))["partitiontable"]
    if table["label"] != "gpt" or table["sectorsize"] != 512:
        raise ValueError("Expected Google's 512-byte sector GPT disk, not a bare filesystem")
    parts = table["partitions"]
    if sorted(p.get("name", "") for p in parts) != ["super", "vbmeta"]:
        raise ValueError("Expected the API 36 disk with vbmeta and super")
    part = next(p for p in parts if p["name"] == "super")
    start, size = part["start"] * 512, part["size"] * 512
    if start + size > image.stat().st_size:
        raise ValueError("Truncated GPT super partition")
    with image.open("rb") as src:
        logical = linear_extents(src, start, size)
    if logical.keys() != PARTITIONS:
        raise ValueError(f"SDK logical partitions do not match the emulator fstab: {sorted(logical)}")
    return str(UUID(part["uuid"])), logical


def physical_layout(image):
    table = json.loads(subprocess.check_output(["sfdisk", "--json", image]))["partitiontable"]
    parts = table["partitions"]
    if (table["label"] != "gpt" or table["sectorsize"] != 512
            or sorted(p.get("name", "") for p in parts) != ["system", "vendor"]):
        raise ValueError("Expected the disposable Tulip system/vendor disk, not an SDK disk")
    areas = {p["name"]: (p["start"] * 512, p["size"] * 512) for p in parts}
    if any(s <= 0 or n <= 0 or s + n > image.stat().st_size for s, n in areas.values()):
        raise ValueError("Invalid Tulip test disk geometry")
    return str(UUID(next(p["uuid"] for p in parts if p["name"] == "system"))), areas


def check_files(image, extent, work, alternatives, optional=()):
    offset, length = extent
    # Inspect filesystem contents without mounting an untrusted image on the host.
    with tempfile.NamedTemporaryFile(dir=work) as raw, image.open("rb") as src:
        src.seek(offset)
        remaining = length
        while remaining:
            chunk = src.read(min(MIB, remaining))
            if not chunk:
                raise ValueError("Truncated logical partition")
            if chunk.count(0) == len(chunk):
                raw.seek(len(chunk), 1)
            else:
                raw.write(chunk)
            remaining -= len(chunk)
        raw.truncate(length)
        raw.flush()
        kind = subprocess.check_output(["blkid", "-p", "-s", "TYPE", "-o", "value", raw.name], text=True).strip()
        if kind not in ("ext4", "erofs"):
            raise ValueError(f"Unsupported Android filesystem: {kind}")
        present = set()
        for choices in [*alternatives, *((p,) for p in optional)]:
            for path in choices:
                if kind == "ext4":
                    result = subprocess.run(["debugfs", "-R", f"stat {path}", raw.name], capture_output=True)
                    # debugfs can exit zero on a lookup miss; require an inode record.
                    found = result.returncode == 0 and re.search(rb"^Inode:\s*\d+\s+Type:\s*(regular|symlink)", result.stdout, re.M)
                else:
                    found = subprocess.run(["dump.erofs", f"--path={path}", raw.name], capture_output=True).returncode == 0
                if found:
                    present.add(path)
                    print(f"{kind}: {path}", flush=True)
                    break
            else:
                if choices[0] in optional:
                    continue
                raise ValueError(f"Android filesystem lacks {' or '.join(choices)}")

        return present


def sdk_boot_args(vendor_files):
    # Prefer the vendor's installed rc after switch_root. The test ramdisk still
    # carries the five-partition fstab under its original Tulip suffix.
    if "/etc/init/hw/init.ranchu.rc" in vendor_files:
        return ["androidboot.hardware=ranchu", "androidboot.fstab_suffix=tulip",
                "androidboot.super_partition=super"]
    return ["androidboot.hardware=tulip", "androidboot.super_partition=super"]


CONSOLE_PREFIX = re.compile(r"^(?:<\d+>)?\s*(?:\[\s*(\d+\.\d+)\]\s*)?(?:\[\s*T\s*\d+\]\s*)?")
SDK_SYSTEM_SHA256 = '70f9e5d0091d5d5e1c8b013d2d3e108d0229c568f13393376cd14834f8084d2e'
VDC_COMMANDS = {
    'checkpoint prepareCheckpoint': 'PREPARE_CHECKPOINT',
    '--wait cryptfs enablefilecrypto': 'ENABLE_FILE_CRYPTO',
    'keymaster earlyBootEnded': 'EARLY_BOOT_ENDED',
    '--wait cryptfs init_user0': 'INIT_USER0',
}
VDC_EXEC = re.compile(r'exec \d+ \(/system/bin/vdc ([^)]*)\)')


def early_boot_error(message):
    return message.startswith((
        'vold: keystore2 Communication with Keystore earlyBootEnded failed',
        'vold: keystore2 Keystore earlyBootEnded returned service specific error:',
        'vold: Unable to connect to keystore2 maintenance service for earlyBootEnded'))


def property_observed(message, key, value):
    # Require a complete init message. A quoted or truncated wait is insufficient.
    prop = re.escape(f'{key}={value}')
    return re.fullmatch(
        rf"init: (?:processing action \({prop}\)(?: from \([^()]+\))?"
        rf"|Wait for property '{prop}' took \d+(?:\.\d+)?ms"
        rf'|start_waiting_for_property\("{re.escape(key)}", "{re.escape(value)}"\): already set)',
        message) is not None


class SDKProgress:
    """Independent serial observations, not storage or framework success gates."""

    services = {
        'apexd-bootstrap': 'APEX_BOOTSTRAP',
        'apexd': 'APEX_NORMAL',
        'apexd-snapshotde': 'APEX_SNAPSHOTDE',
        'odsign': 'ODSIGN',
        'vendor.dlkm_loader': 'VENDOR_DLKM_LOADER',
        'surfaceflinger': 'SURFACEFLINGER',
        'vendor.sensors-hal-multihal': 'SENSORS_MULTIHAL',
        'goldfish-logcat': 'GOLDFISH_LOGCAT',
        'zygote': 'PRIMARY_ZYGOTE',
    }
    properties = {
        ('keystore.module_hash.sent', 'true'): 'KEYSTORE_MODULE_HASH_ACKNOWLEDGED',
        ('apexd.status', 'ready'): 'APEX_READY_ACKNOWLEDGED',
        ('odsign.key.done', '1'): 'ODSIGN_KEY_DONE_ACKNOWLEDGED',
        ('odsign.verification.done', '1'): 'ODSIGN_VERIFICATION_ACKNOWLEDGED',
    }
    start = re.compile(r"init: \.\.\. started service '([^']+)' has pid ([1-9]\d*)")
    exit = re.compile(
        r"init: Service '([^']+)' \(pid ([1-9]\d*)\) (exited with status|received signal) (\d+)"
        r"(?: waiting took \d+(?:\.\d+)? seconds| oneshot service took \d+(?:\.\d+)? seconds in background)?")

    def __init__(self):
        labels = [*self.services.values(), 'ZRAM_MODPROBE']
        self.starts = {label: [] for label in labels}
        self.exits = {label: [] for label in labels}
        self.pending = set()
        self.odsign_stop_pid = None
        self.odsign_self_stopped = self.snapshot_ready = False
        self.acknowledged = {label: False for label in self.properties.values()}
        self.mounts = self.decompressions = self.activation_errors = 0
        self.activation_reported = self.onstart_done = self.marked_activated = False

    def label(self, service):
        if re.fullmatch(r'exec \d+ \(/system/bin/modprobe -a -d /system/lib/modules zram\.ko\)', service):
            return 'ZRAM_MODPROBE'
        return self.services.get(service)

    def observe(self, message):
        for (key, value), label in self.properties.items():
            self.acknowledged[label] |= property_observed(message, key, value)
        # The exact apexd tag excludes bootstrap and snapshotde. Counts are
        # progress only: individual mounts and a package summary are not an
        # init acknowledgement that apexd.status has reached activated.
        self.mounts += bool(re.fullmatch(r'apexd: Successfully mounted package \S+ on \S+ duration=\d+', message))
        self.decompressions += bool(re.fullmatch(r'apexd: Processing compressed APEX \S+', message))
        self.activation_errors += message.startswith((
            'apexd: Failed to process compressed APEX:', 'apexd: Failed to activate '))
        self.activation_reported |= bool(re.fullmatch(r'apexd: Activated \d+ packages\.', message))
        self.onstart_done |= bool(re.fullmatch(r'apexd: OnStart done, duration=\d+', message))
        self.marked_activated |= message == 'apexd: Marking APEXd as activated'
        self.snapshot_ready |= message == 'apexd-snapshotde: Marking APEXd as ready'
        stop = re.fullmatch(r"init: Control message: Processed ctl.stop for 'odsign' from pid: ([1-9]\d*) \(/system/bin/odsign\)", message)
        if stop and ('odsign', stop[1]) in self.pending:
            self.odsign_stop_pid = stop[1]
        started = self.start.fullmatch(message)
        if started and (label := self.label(started[1])):
            if label == 'ODSIGN':
                self.odsign_stop_pid = None
            identity = (started[1], started[2])
            self.starts[label].append(identity)
            self.pending.add(identity)
        exited = self.exit.fullmatch(message)
        if exited and (label := self.label(exited[1])):
            identity = (exited[1], exited[2])
            matched = identity in self.pending
            self.pending.discard(identity)
            status = exited[4] if exited[3] == 'exited with status' else 'signal-' + exited[4]
            if label == 'ODSIGN' and exited[2] == self.odsign_stop_pid:
                self.odsign_self_stopped |= matched and status == 'signal-9'
                self.odsign_stop_pid = None
            self.exits[label].append((*identity, status, matched))

    def report(self):
        observations = {
            'APEX_NORMAL_PACKAGE_MOUNTS': self.mounts,
            'APEX_NORMAL_DECOMPRESSION_ATTEMPTS': self.decompressions,
            'APEX_NORMAL_ACTIVATION_ERRORS': self.activation_errors,
            'APEX_NORMAL_ACTIVATION_REPORTED': self.activation_reported,
            'APEX_NORMAL_ONSTART_DONE': self.onstart_done,
            'APEX_NORMAL_MARKED_ACTIVATED': self.marked_activated,
            'APEX_SNAPSHOTDE_MARKED_READY': self.snapshot_ready,
            'ODSIGN_SELF_STOP_SIGNAL_9': self.odsign_self_stopped,
            **self.acknowledged,
        }
        details = []
        for label, exits in self.exits.items():
            starts = self.starts[label]
            observations.update({
                f'{label}_STARTED': bool(starts),
                f'{label}_START_COUNT': len(starts),
                f'{label}_EXIT_COUNT': len(exits),
                f'{label}_SIGABRT_COUNT': sum(status == 'signal-6' and matched
                                              for _, _, status, matched in exits),
                f'{label}_EXITED_ZERO': bool(starts) and len(starts) == len(exits)
                    and all(status == '0' and matched for _, _, status, matched in exits),
                f'{label}_EXIT_FAILURE': any(status != '0' for _, _, status, _ in exits),
                f'{label}_UNMATCHED_EXIT': any(not matched for _, _, _, matched in exits),
            })
            for index, (service, pid, status, matched) in enumerate(exits, 1):
                details.append(f'SDK_SERVICE_EXIT[{label}][{index}]=service={service};pid={pid};'
                               f'status={status};matched_start={int(matched)}')
        return observations, details


class FrameworkEvidence:
    """Keep manager and framework observations within one manager lifetime."""

    checkpoint = re.compile(r'exec [1-9]\d* \(/system/bin/vdc checkpoint markBootAttempt\)')

    def __init__(self, pinned_sdk):
        self.pinned_sdk = pinned_sdk
        self.entered = self.ambiguous = self.clock_reset = False
        self.last_time = None
        self.reset()

    def reset(self, pid=None):
        self.manager = pid
        self.driver = self.acknowledged = self.roundtrip = False
        self.pending = None
        self.zygote = self.completed = False
        self.zygote_pid = None
        self.current_completion = False

    def observe(self, message, timestamp):
        if message == 'init: init second stage started!':
            self.ambiguous |= self.entered
            self.entered = True
        elif message == 'init: init first stage started!' or message.startswith('Booting Linux on physical CPU '):
            self.ambiguous = True
        if timestamp:
            now = float(timestamp)
            self.clock_reset |= self.last_time is not None and now < self.last_time
            self.last_time = now

        start = SDKProgress.start.fullmatch(message)
        exit_record = SDKProgress.exit.fullmatch(message)
        event = start or exit_record
        if start and start[1] == 'servicemanager':
            self.reset(start[2])
        elif (message.startswith(("init: Service 'servicemanager' ",
                                  "init: starting service 'servicemanager'...",
                                  "init: ... started service 'servicemanager' ",
                                  'servicemanager: Failed to set servicemanager ready property',
                                  'servicemanager: Could not become context manager'))
              or re.match(r"init: Sending signal \d+ to service 'servicemanager' ", message)
              or property_observed(message, 'servicemanager.ready', 'false')
              or (event and event[2] == self.manager)):
            self.reset()
        elif message == 'servicemanager: Starting sm instance on /dev/binder':
            if self.driver:  # A second banner without an intervening PID has unknown identity.
                self.reset()
            self.driver = self.manager is not None
        elif self.pinned_sdk and self.driver and event:
            # Android 16 vdc needs a non-null checkService("vold") reply and a
            # successful synchronous IVold call. Init's exec wrapper only starts it.
            identity = event[1], event[2]
            if self.pending and (event[1] == self.pending[0] or event[2] == self.pending[1]):
                if (exit_record and identity == self.pending and exit_record.group(3, 4) == ('exited with status', '0')
                        and re.search(r' waiting took \d+\.\d+ seconds$', message)):
                    self.roundtrip = True
                self.pending = None
            elif start and self.checkpoint.fullmatch(start[1]):
                self.pending = identity
        elif self.pending and message.startswith((f"init: Service '{self.pending[0]}' ",
                                                  'vdc: Failed to obtain vold Binder',
                                                  'vdc: Command: checkpoint markBootAttempt Failed:')):
            self.pending = None

        self.acknowledged |= property_observed(message, 'servicemanager.ready', 'true')
        # Retain historical observations for diagnostics. A new Zygote must
        # have its own completion evidence, even if the manager survived.
        if start and start[1] == 'zygote':
            self.zygote = True
            self.zygote_pid = start[2]
            self.current_completion = False
        elif (message.startswith("init: starting service 'zygote'...")
              or re.match(r"init: Sending signal (?:9|15) to service 'zygote' ", message)
              or (event and event[2] == self.zygote_pid)):
            self.zygote_pid = None
            self.current_completion = False
        if property_observed(message, 'sys.boot_completed', '1'):
            self.completed = True
            self.current_completion = self.ready and self.zygote_pid is not None
        elif property_observed(message, 'sys.boot_completed', '0'):
            self.current_completion = False

    @property
    def confirmed(self):
        return self.pinned_sdk and self.entered and not self.ambiguous and not self.clock_reset and self.roundtrip

    @property
    def ready(self):
        return not self.ambiguous and (self.acknowledged or self.confirmed)


class UserdataMount:
    """Correlate Ranchu's read-only probe with the final writable ext4 mount."""

    def __init__(self):
        self.raw = self.uuid = self.mapper = None
        self.phase = 'probe'

    def observe(self, message, devices):
        # Vold logs its final mount to logd. The kernel logs both the temporary
        # check_fs mount and the persistent mount to the serial console.
        probe = re.fullmatch(r'EXT4-fs \((vdc1?)\): mounted filesystem ([a-f0-9-]{36}) ro .*', message)
        if probe:
            try:
                value = UUID(probe[2])
            except ValueError:
                return
            if value.int and str(value) == probe[2]:
                self.raw = probe[1]
                self.uuid, self.phase = str(value), 'raw'
            return
        if not self.uuid:
            return
        if self.phase == 'raw' and message == f'init: [libfs_mgr] __mount(source=/dev/block/{self.raw},target=/data,type=ext4)=0: Success':
            self.phase = 'bound'
        elif self.phase == 'bound' and message == f'EXT4-fs ({self.raw}): unmounting filesystem {self.uuid}.':
            self.phase = 'unmounted'
        elif self.phase == 'unmounted' and message == f'init: Calling: /system/bin/vdc cryptfs encryptFstab /dev/block/{self.raw} /data false ext4 false 0':
            self.phase = 'encrypt'
        elif self.phase in ('encrypt', 'checked'):
            mount = re.fullmatch(r'EXT4-fs \((dm-\d+)\): mounted filesystem (\S+) r/w .*', message)
            if mount and mount[2] == self.uuid and '/dev/block/' + mount[1] not in devices:
                if self.phase == 'encrypt':
                    self.mapper, self.phase = mount[1], 'check'
                elif mount[1] == self.mapper:
                    self.phase = 'mounted'
        elif message == f'EXT4-fs ({self.mapper}): unmounting filesystem {self.uuid}.':
            self.phase = 'checked' if self.phase == 'check' else 'invalid'
        elif self.phase == 'mounted' and re.fullmatch(
                r"init: Command 'mount_all /vendor/etc/fstab.ranchu --late' action=late-fs "
                r"\(/vendor/etc/init/hw/init.ranchu.rc:\d+\) took \d+ms and succeeded", message):
            self.phase = 'complete'


def judge(lines, physical=False, require="entry", *, sdk_sha256=None):
    """Report independent observations, then require the requested boot milestone."""
    devices, mounted = {}, set()
    required = {"system", "vendor"} if physical else PARTITIONS
    switched = entered = mounts_before_entry = False
    diagnostic = fatal = None
    first_denial = None
    enforcing = None
    coldboot_denied = coldboot_done = coldboot_wait = False
    policy_loaded = enforcement_lost = False
    framework = FrameworkEvidence(not physical and sdk_sha256 == SDK_SYSTEM_SHA256)
    first_avc = None
    metadata = data_mapper = post_data = vendor_policy = False
    direct_mount = None
    userdata = UserdataMount()
    progress = SDKProgress()
    exits = {name: [] for name in VDC_COMMANDS}
    storage_failure = None
    early_error = keystore_died = binder_activity = apex_activated = False
    ordered_exits = []
    pending_vdc = None
    mismatched_vdc = False

    for line in lines:
        if not entered and not devices and re.search(r'__mount\(source=/dev/block/by-name/metadata,target=/metadata,type=ext4\)=0:', line):
            metadata = True
        if physical:
            mount = re.search(r"__mount\(source=/dev/block/by-name/(system|vendor),target=/(\w+),type=(?:ext4|erofs)\)=0:", line)
            if mount and mount[1] == mount[2]:
                mounted.add(mount[2])
        else:
            mapping = re.search(r"Created logical partition (\w+) on device (/dev/block/dm-\d+)\b", line)
            if mapping:
                devices[mapping[2]] = mapping[1]
            mount = re.search(r"__mount\(source=(/dev/block/dm-\d+),target=/(\w+),type=(?:ext4|erofs)\)=0:", line)
            if mount and devices.get(mount[1]) == mount[2]:
                mounted.add(mount[2])
        if "init: Switching root to '/system'" in line and "system" in mounted:
            switched = True
        if re.search(r"\binit: init second stage started!\s*$", line) and switched:
            entered = True
            mounts_before_entry = required <= mounted
        if re.search(r"\btype=1403\b.*\blsm=selinux\s+res=1\b", line):
            policy_loaded = True
        mode = re.search(r"\benforcing=([01])\s+old_enforcing=[01]\b", line)
        if mode:
            enforcing = mode[1] == "1"
            enforcement_lost |= not enforcing
        denied = re.search(r"\bavc:\s*denied\b", line)
        if denied and not first_avc:
            first_avc = line.strip()
        if "SELinux permission check failed" in line or (denied and "tclass=property_service" in line):
            if not first_denial:
                first_denial = line.strip()
            if re.search(r"(?:property 'ro\.cold_boot_done'|property=ro\.cold_boot_done(?=\s|$))", line):
                coldboot_denied = True
        if entered:
            text = line.strip()
            prefix = CONSOLE_PREFIX.match(text)
            message = text[prefix.end():]
            framework.observe(message, prefix[1])
            if not physical:
                progress.observe(message)
            if metadata and not physical:
                userdata.observe(message, devices)
            data = re.match(r'(?:init|vold): \[libfs_mgr\] __mount\(source=/dev/block/([^,]+),target=/data,type=ext4\)=0:', message)
            unmount = re.fullmatch(r'EXT4-fs \((dm-\d+)\): unmounting filesystem \S+\.', message)
            if metadata and data:
                source = data[1]
                direct_mount = None
                if source == 'mapper/userdata':
                    direct_mount = userdata.mapper if userdata.phase in ('mounted', 'complete') else source
                elif re.fullmatch(r'dm-\d+', source) and '/dev/block/' + source not in devices:
                    direct_mount = source
                if userdata.phase in ('mounted', 'complete') and direct_mount != userdata.mapper:
                    userdata.phase = 'invalid'
            elif re.fullmatch(r'(?:init|vold): \[libfs_mgr\] umount_retry\(\): unmount\(/data\) succeeded', message):
                direct_mount = None
                if userdata.phase in ('mounted', 'complete'):
                    userdata.phase = 'invalid'
            elif unmount and (unmount[1] == direct_mount or (
                    direct_mount == 'mapper/userdata' and '/dev/block/' + unmount[1] not in devices)):
                # Without a numbered binding for the alias, an unmount of an
                # unidentified mapper makes continued /data access uncertain.
                direct_mount = None
            data_mapper = direct_mount is not None or userdata.phase == 'complete'
            if data or not data_mapper:
                # Evidence from an earlier mount cannot complete a later one.
                post_data = vendor_policy = False
                ordered_exits.clear()
                pending_vdc = None
            if data_mapper and message.startswith('init: processing action (post-fs-data)'):
                post_data = True
            if post_data and re.fullmatch(r'init: Encryption policy of /data/vendor set to [0-9a-f]{32} v2 modes 1/4 flags 0x[0-9a-f]+', message):
                vendor_policy = True
            # A successful init exec action only confirms launch. Even a zero
            # vdc exit can coincide with a vold error and a Keystore abort.
            start = SDKProgress.start.fullmatch(message)
            event = start or SDKProgress.exit.fullmatch(message)
            command = event and VDC_EXEC.fullmatch(event[1])
            if command and command[1] in exits:
                # These are synchronous execs. Match the full service name
                # (including exec number) and PID on this writable mount.
                identity = event[1], event[2]
                if start:
                    mismatched_vdc |= not post_data or pending_vdc is not None
                    pending_vdc = identity
                else:
                    mismatched_vdc |= identity != pending_vdc or ' oneshot service took ' in message
                    pending_vdc = None
                    status = event[4] if event[3] == 'exited with status' else 'signal-' + event[4]
                    exits[command[1]].append(status)
                    if post_data and status == '0':
                        ordered_exits.append(command[1])
                    if status != '0' and not storage_failure:
                        storage_failure = line.strip()
            elif event and pending_vdc and event[2] == pending_vdc[1]:
                mismatched_vdc = True
            early_error |= early_boot_error(message)
            keystore_died |= bool(re.match(r"init: Service 'keystore2' \(pid \d+\) (?:received signal|exited with status) \d+\b", message))
            if not storage_failure and (early_error or keystore_died or re.match(
                    r"init: (?:Failure .*?: (?:enablefilecrypto|init_user0)_failed|Command '(?:installkey /data|init_user0)' .* failed:)"
                    r"|vdc: Command: cryptfs (?:init_user0|enablefilecrypto) Failed:", message)):
                storage_failure = line.strip()
            # A start request or a wait action is not positive evidence of readiness.
            coldboot_wait |= "init: processing action (wait_for_coldboot_done)" in line
            coldboot_done |= property_observed(message, 'ro.cold_boot_done', 'true')
            binder_activity |= bool(re.fullmatch(
                r'servicemanager: Caller\(pid=[1-9]\d*,uid=\d+,sid=u:r:\w+:s0\) Found \S+ in (?:framework|device) VINTF manifest\.', message))
            apex_activated |= property_observed(message, 'apexd.status', 'activated')
        early_failure = re.search(r"Could not (?:read logical partition metadata|locate logical partition tables)|Failed to mount required partitions early", line)
        init_failure = switched and re.search(r"(?:init:|SELinux:|linker:).*?(?:failed|cannot|unable|could not|not found|error:)", line, re.I)
        if not diagnostic and (early_failure or init_failure):
            diagnostic = line.strip()
        if not fatal and re.search(r'Kernel panic|reboot: Restarting system|CANNOT LINK EXECUTABLE "/system/bin/init"|execv\("/system/bin/init"\) failed|InitFatalReboot', line):
            fatal = line.strip()
    detail = (f"mounted={','.join(sorted(mounted)) or 'none'}; switched root={switched}; second-stage entry={entered}; "
              f"first init diagnostic: {diagnostic or 'none'}; fatal: {fatal or 'none recorded'}")
    detail += f"\nSELinux enforcing transition={enforcing}, coldboot property denied={coldboot_denied}"
    if first_denial:
        detail += f"\nFirst property denial after second stage: {first_denial}"
    if first_avc:
        detail += f"\nFirst AVC denial: {first_avc}"
    if storage_failure:
        detail += f"\nFirst storage service failure: {storage_failure}"
    for operation, statuses in exits.items():
        if statuses:
            detail += f"\nVDC_CHILD_EXIT[{operation}]={','.join(statuses)}"
    user0 = (data_mapper and ordered_exits == list(VDC_COMMANDS)
             and not mismatched_vdc and pending_vdc is None
             and all(statuses == ['0'] for statuses in exits.values()) and not storage_failure)
    policy = policy_loaded and enforcing is True and not enforcement_lost
    milestones = {
        "FIRST_STAGE_MOUNTS_PASS": mounts_before_entry,
        "SECOND_STAGE_ENTERED": entered,
        "SELINUX_POLICY_LOADED_AND_ENFORCING": policy,
        "NO_UNHANDLED_PROPERTY_DENIALS": entered and not first_denial,
        "NO_AVC_DENIALS": entered and not first_avc,
        "COLDBOOT_SET_DENIED": coldboot_denied,
        "COLDBOOT_WAIT_ACTION": coldboot_wait,
        "COLDBOOT_ACKNOWLEDGED": coldboot_done,
        "METADATA_MOUNTED_FIRST_STAGE": metadata,
        "USERDATA_MOUNTED_VIA_DM": data_mapper,
        "USERDATA_RW_UUID_CORRELATED": userdata.phase == 'complete',
        "VENDOR_FSCRYPT_POLICY_SET": vendor_policy,
        "POST_FS_DATA_AFTER_DM_MOUNT": post_data,
        **{f'{label}_EXITED_ZERO': exits[cmd] == ['0'] for cmd, label in VDC_COMMANDS.items()},
        "EARLY_BOOT_ENDED_ERROR": early_error,
        "KEYSTORE_TERMINATED": keystore_died,
        "ORDERED_USER0_COMMANDS_PASSED": user0,
        "APEX_ACTIVATION_ACKNOWLEDGED": apex_activated,
        "SERVICE_MANAGER_BINDER_ACTIVITY": binder_activity,
        "SERVICE_MANAGER_READY": framework.ready,
        "ZYGOTE_STARTED": framework.zygote,
        "ZYGOTE_PID_CURRENT": framework.zygote_pid is not None,
        "BOOT_COMPLETED_WITH_CURRENT_ZYGOTE": framework.current_completion,
        "SYS_BOOT_COMPLETED": framework.completed,
    }
    for name, observed in milestones.items():
        detail += f"\n{name}={int(observed)}"
    if not physical:
        detail += f'\nSERVICE_MANAGER_PROPERTY_ACKNOWLEDGED={int(framework.acknowledged)}'
        detail += f'\nSERVICE_MANAGER_ROUNDTRIP_CONFIRMED={int(framework.confirmed)}'
        observations, service_exits = progress.report()
        for name, observed in observations.items():
            detail += f'\n{name}={int(observed)}'
        for record in service_exits:
            detail += '\n' + record
    entry = mounts_before_entry and not fatal
    clean = entry and policy and coldboot_done and not first_avc and not first_denial
    passed = {"entry": entry, "enforcing": clean,
              "storage": clean and data_mapper and post_data,
              "user0": clean and user0,
              "framework": clean and not storage_failure and framework.ready and framework.current_completion}[require]
    return passed, detail + f"\nRequired milestone {require}: {'PASS' if passed else 'FAIL'}"


def sdk_logcat_args(path):
    # Android's goldfish-logcat writes to the second HVC console. The first
    # port consumes hvc0. Keep both after the existing disk transports.
    if path.exists() or path.is_symlink():
        raise ValueError(f'Refusing to overwrite SDK logcat output: {path}')
    return ['-device', 'virtio-serial-device,id=logserial,max_ports=2',
            '-chardev', 'null,id=hvc0sink',
            '-device', 'virtconsole,bus=logserial.0,nr=0,chardev=hvc0sink',
            '-chardev', f"file,id=sdklog,path={str(path).replace(',', ',,')},append=off",
            '-device', 'virtconsole,bus=logserial.0,nr=1,chardev=sdklog']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require", choices=("entry", "enforcing", "storage", "user0", "framework"), default="enforcing")
    parser.add_argument("--sdk-storage", action="store_true", help="attach disposable SDK metadata and userdata disks")
    parser.add_argument("--tulip-physical", action="store_true", help="physical disk prepared from a checked Tulip product")
    for arg in ("kernel", "boot_img", "disk_img", "new_output_dir"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    if args.sdk_storage and args.tulip_physical:
        parser.error("SDK disks require the SDK guest")
    if args.require in ('storage', 'user0') and not args.sdk_storage:
        parser.error("storage evidence requires --sdk-storage")
    for p in (args.kernel, args.boot_img, args.disk_img):
        if not p.is_file():
            raise ValueError(f"Expected a regular input file: {p}")
    out = args.new_output_dir.resolve()
    out.mkdir(parents=True, exist_ok=False)
    log = out / "console.log"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        initrd = work / "ramdisk.gz"
        phone_args = extract_ramdisk(args.boot_img, initrd)
        vendor_checks = [("/etc/selinux/vendor_sepolicy.cil", "/etc/selinux/precompiled_sepolicy")]
        sdk_sha256 = None
        if args.tulip_physical:
            boot_uuid, areas = physical_layout(args.disk_img)
            android_args = [a for a in phone_args if a.startswith("androidboot.") and not a.startswith(
                ("androidboot.boot_devices=", "androidboot.boot_part_uuid=", "androidboot.console="))]
            if "androidboot.hardware=tulip" not in android_args or any(a.startswith("androidboot.super_partition=") for a in android_args):
                raise ValueError("Expected the Tulip product's physical ramdisk, not the emulator control")
            vendor_checks += [("/etc/fstab.tulip",), ("/etc/init/hw/init.tulip.rc",),
                              ("/etc/init/hw/init.tulip.usb.rc",)]
        else:
            boot_uuid, areas = sdk_layout(args.disk_img)
            digest = hashlib.sha256()
            with args.disk_img.open('rb') as disk:
                for chunk in iter(lambda: disk.read(MIB), b''):
                    digest.update(chunk)
            sdk_sha256 = digest.hexdigest()
            print('SDK system.img SHA-256:', sdk_sha256, flush=True)
        print(f"Boot partition UUID={boot_uuid}; partitions: {', '.join(sorted(areas))}", flush=True)
        check_files(args.disk_img, areas["system"], work, [("/system/bin/init",),
                    ("/system/bin/bootstrap/linker64", "/system/bin/linker64"),
                    ("/system/lib64/bootstrap/libc.so", "/system/lib64/libc.so"), ("/system/etc/selinux/plat_sepolicy.cil",)])
        optional = () if args.tulip_physical else ("/etc/init/hw/init.ranchu.rc", "/etc/fstab.ranchu")
        present = check_files(args.disk_img, areas["vendor"], work, vendor_checks, optional)
        if not args.tulip_physical:
            android_args = sdk_boot_args(present)
            print("SDK boot options:", *android_args, flush=True)
        extra_disks = []
        if args.sdk_storage:
            if not set(optional) <= present:
                raise ValueError('SDK storage requires the installed ranchu init and fstab')
            if sdk_sha256 != SDK_SYSTEM_SHA256:
                raise ValueError('Partitioned SDK storage requires the pinned API 36 system.img')
            storage = runpy.run_path(str(Path(__file__).with_name('sdk_storage.py')))
            android_args.append('androidboot.boot_devices=' + storage['BOOT_DEVICES'])
            extra_disks = storage['create_disks'](work)
            android_args.append('androidboot.logcat=*:V')
            extra_disks.extend(sdk_logcat_args(out / 'logcat.txt'))
        else:
            android_args.append(f"androidboot.boot_part_uuid={boot_uuid}")
        overlay = work / "guest.qcow2"
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b", args.disk_img.resolve(), overlay], check=True)
        if args.sdk_storage:
            storage['partition_paths'](args.disk_img, areas['vendor'], overlay)
        cmd = ["qemu-system-aarch64", "-M", "virt", "-cpu", "max", "-smp", "2", "-m", "3G",
               "-nographic", "-monitor", "none", "-no-reboot", "-nic", "none", "-kernel", args.kernel,
               "-initrd", initrd, "-object", "rng-random,id=rng0,filename=/dev/urandom",
               "-device", "virtio-rng-device,rng=rng0", "-device", "virtio-scsi-device,id=scsi0",
               "-drive", f"file={str(overlay).replace(',', ',,')},format=qcow2,if=none,id=android",
                "-device", "scsi-hd,drive=android,bus=scsi0.0", *extra_disks, "-append",
               "console=ttyAMA0 earlycon=pl011,0x9000000 panic=-1 loglevel=7 printk.devkmsg=on " + " ".join(android_args)]
        with log.open("xb") as console:
            try:
                rc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=console,
                                    stderr=subprocess.STDOUT, timeout=5400 if args.sdk_storage else 600).returncode
            except subprocess.TimeoutExpired:
                rc = None
        print(f"QEMU: {'observation window expired' if rc is None else f'exit {rc}'}; console: {log}")
    with log.open(errors="replace") as console:
        passed, detail = judge(console, physical=args.tulip_physical, require=args.require, sdk_sha256=sdk_sha256)
    print(detail)
    if passed and rc in (0, None):
        print(f"Guest reached the requested {args.require} milestone.")
        return 0
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Android second-stage test: {error}")
