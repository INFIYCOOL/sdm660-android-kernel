"""Check one finite, boot-labelled synthetic monotonic threadtime stream."""

import json
from pathlib import Path
import re
import runpy
import sys


SCRIPTS = Path(__file__).resolve().parents[7] / 'scripts'
parser = runpy.run_path(str(SCRIPTS / 'tulip-first-failure.py'))
boot = parser['boot']
FIRST = 'init first stage started!'
SECOND = 'init second stage started!'
LAUNCH = re.compile(r"(?:\.\.\. )?started service 'zygote' has pid ([1-9][0-9]*)")
FORK = re.compile(r'System server process ([1-9][0-9]*) has been created')
ENTER = 'Entered the Android system server!'
SERVER_DEATH = re.compile(r'System server process(?: [0-9]+)? has died\b')
RESTART = re.compile(
    r"(?:(?:restart(?:ing)?|stopping|killing) service |Control message: Processed ctl\.(?:restart|stop) for "
    r"|Sending signal [0-9]+ to service )'(?:zygote|system_server)'", re.I)
COMPLETION = re.compile(
    r'processing action \(sys\.boot_completed=1\)(?: from \([^()]+\))?'
    r"|Wait for property 'sys\.boot_completed=1' took [0-9]+ms"
    r'|start_waiting_for_property\("sys\.boot_completed", "1"\): already set')


def report(status, zygote=False, server=False, completed=False):
    return {'status': status, 'zygote': zygote, 'system_server': server,
            'boot_completed': completed}


def check(lines):
    label = previous = zygote = child = None
    first = second = entered = completed = False
    init_markers = []
    for raw in lines:
        token, _, text = raw.rstrip('\r\n').partition(' ')
        record = parser['RECORD'].fullmatch(text.lstrip())
        if not re.fullmatch(r'boot=[A-Za-z0-9_-]{1,64}', token) or not record or not record[1]:
            return report('invalid_record')
        stamp, pid, level, tag, message = record.groups()
        seconds, fraction = stamp.split('.')
        now = (int(seconds), fraction.ljust(9, '0'))
        if label is not None and (token != label or now < previous):
            return report('boot_conflict')
        label, previous = token, now

        if (message.startswith(('InitFatalReboot', 'Kernel panic', 'Restarting system',
                                'reboot: Restarting system', 'Zygote died with',
                                'System server died', 'Restarting Zygote'))
                or SERVER_DEATH.match(message)
                or (level == 'F' and pid in ('1', zygote, child))
                or (tag == 'AndroidRuntime' and message.startswith('*** FATAL EXCEPTION IN SYSTEM PROCESS'))):
            return report('restart')

        if pid == '1' and tag == 'init':
            event = 'init: ' + message
            if message in (FIRST, SECOND):
                if second or (first and message == FIRST):
                    return report('boot_conflict')
                if level != 'I':
                    return report('invalid_record')
                if message == FIRST:
                    first = True
                else:
                    second = True
                    init_markers.append(event)
                continue

            start, exit_event = boot['START'].match(event), boot['EXIT'].match(event)
            if exit_event and (exit_event[1] in ('zygote', 'system_server')
                               or exit_event[2] in (zygote, child)):
                return report('restart')
            if RESTART.match(message):
                return report('restart')
            if zygote and message.startswith("starting service 'zygote'"):
                return report('restart')
            if start and start[1] == 'zygote':
                if zygote:
                    return report('restart')
                if not second or level != 'I' or not LAUNCH.fullmatch(message) or start[2] == '1':
                    return report('invalid_sequence')
                zygote = start[2]
                init_markers.append(event)
            elif start and (start[2] in (zygote, child) or start[1] == 'system_server'):
                return report('identity_conflict')
            elif level == 'I' and COMPLETION.fullmatch(message):
                if not entered:
                    return report('invalid_sequence')
                if not completed:
                    init_markers.append(event)
                    completed = True
            elif boot['property_observed'](event, 'sys.boot_completed', '0'):
                return report('restart')

        elif tag == 'Zygote' and (fork := FORK.fullmatch(message)):
            if child:
                return report('restart')
            if level != 'I' or pid != zygote or fork[1] in ('1', zygote):
                return report('identity_conflict')
            child = fork[1]
        elif tag == 'SystemServer' and message == ENTER:
            if entered:
                return report('restart')
            if level != 'I' or pid != child:
                return report('identity_conflict')
            entered = True

    # Keep reading after completion so a later restart invalidates the run.
    progress = boot['progress'](init_markers)
    launched = progress['zygote_pid_seen']
    done = launched and entered and progress['boot_completed_after_zygote']
    return report('complete' if done else 'incomplete', launched, entered, done)


if __name__ == '__main__':
    try:
        result = check(line.decode('utf-8') for line in sys.stdin.buffer)
    except (UnicodeDecodeError, OSError):
        result = report('invalid_record')
    print(json.dumps(result))
    sys.exit(0 if result['status'] == 'complete' else 1)
