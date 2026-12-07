#!/usr/bin/env python3
# CS 158A - CC project
# Runs E3, E4 and E5 on the dumbbell from dumbbell.py and saves the raw files
# with the names the analyze_e3/e4/e5.py scripts look for.
#
#   E3: snd0 (delay 10ms) and snd1 (--delay1) run the SAME algorithm at once
#       data/e3/e3_d{delay1}_{algo}_t{t}_snd{0,1}.json / _ss.txt
#   E4: snd0 = BBR, snd1 = CUBIC, same RTT, for each --buf
#       data/e4/e4_b{buf}_bbr_t{t}_snd0.json / _ss.txt
#       data/e4/e4_b{buf}_cubic_t{t}_snd1.json / _ss.txt
#   E5: one flow on snd0 with random loss on s1->s2
#       data/e5/e5_l{loss}_{algo}_t{t}.json / _ss.txt
#
# Each configuration also saves a ping from each sender with an empty queue
# (e.g. data/e3/e3_d40_ping_snd1.txt) so RTT_min is measured, not assumed.
#
# run (needs root + mininet, same VM as E1/E2):
#   sudo python3 run_experiments.py --dry-run           # just print the plan
#   sudo python3 run_experiments.py                     # E3, E4, E5
#   sudo python3 run_experiments.py --exp e4 --trials 3
#   sudo python3 run_experiments.py --exp e3 --delay1 20 40
#
# Existing files are skipped, so if it gets interrupted just run it again.

import argparse
import json
import os
import sys
import time

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')

BW = 50
DELAY_MS = 10            # snd0's one-way delay everywhere (RTT_min ~ 20 ms)
ALGOS = ['reno', 'cubic', 'bbr']
SS_PERIOD_S = 0.01       # ss sampling period (same sampler as E1/E2)
SETTLE_S = 2             # pause between trials so the queue drains

DEFAULTS = {
    'delay1': ['20', '40'],          # E3: snd1 one-way delay in ms
    'buf': ['0.1', '1', '4'],        # E4: buffer in BDP (same as E2)
    'loss': ['0.01', '0.1', '1'],    # E5: --loss in percent (p = 1e-4..1e-2)
}

RCV_IP = {'rcv0': '10.0.0.101', 'rcv1': '10.0.0.102'}


# ---- one flow = iperf3 client + ss sampler on the sender ----

def start_flow(net, snd, rcv, algo, duration, json_path, ss_path):
    host = net.get(snd)
    dst = RCV_IP[rcv]
    # sampler: timestamp line then all sockets to the receiver (control +
    # data connection; ccparse keeps the one with more bytes_acked)
    sampler = (f'while true; do date +%s.%N; ss -tin dst {dst}; '
               f'sleep {SS_PERIOD_S}; done')
    ss_pid = host.cmd(f"bash -c '{sampler}' > {ss_path} 2>&1 & echo $!").strip()
    proc = host.popen(['iperf3', '-c', dst, '-t', str(duration), '-i', '0.5',
                       '-C', algo, '-J'],
                      stdout=open(json_path, 'w'), stderr=sys.stderr)
    return host, proc, ss_pid


def finish_flow(flow):
    host, proc, ss_pid = flow
    proc.wait()
    host.cmd(f'kill {ss_pid} 2>/dev/null')


def run_trial(net, flows, duration):
    # flows: list of (snd, rcv, algo, json_path, ss_path); all start together
    for name in ('snd0', 'snd1'):
        net.get(name).cmd('ip tcp_metrics flush all 2>/dev/null')
    started = [start_flow(net, s, r, a, duration, j, ss)
               for s, r, a, j, ss in flows]
    for f in started:
        finish_flow(f)
    time.sleep(SETTLE_S)


def ping(net, snd, rcv, path):
    out = net.get(snd).cmd(f'ping -c 10 {RCV_IP[rcv]}')
    with open(path, 'w') as f:
        f.write(out)


def done(*paths):
    # a trial counts as done only if its iperf3 json is complete and valid
    # (an interrupted run leaves a partial file, which gets redone)
    for p in paths:
        if not (os.path.exists(p) and os.path.getsize(p) > 0):
            return False
        if p.endswith('.json'):
            try:
                with open(p) as f:
                    d = json.load(f)
                if 'error' in d or not d.get('intervals'):
                    return False
            except ValueError:
                return False
    return True


# ---- the plan: one entry per network configuration ----

def plan(args):
    configs = []
    if 'e3' in args.exp:
        for d1 in args.delay1:
            trials = []
            for algo in ALGOS:
                for t in range(1, args.trials + 1):
                    stem = f'e3_d{d1}_{algo}_t{t}'
                    trials.append([('snd0', 'rcv0', algo, f'{stem}_snd0'),
                                   ('snd1', 'rcv1', algo, f'{stem}_snd1')])
            configs.append({'exp': 'e3', 'tag': f'e3_d{d1}',
                            'net': ['--bw', str(BW), '--delay', f'{DELAY_MS}ms',
                                    '--delay1', f'{d1}ms', '--buf', '1'],
                            'pings': [('snd0', 'rcv0'), ('snd1', 'rcv1')],
                            'trials': trials})
    if 'e4' in args.exp:
        for buf in args.buf:
            trials = [[('snd0', 'rcv0', 'bbr', f'e4_b{buf}_bbr_t{t}_snd0'),
                       ('snd1', 'rcv1', 'cubic', f'e4_b{buf}_cubic_t{t}_snd1')]
                      for t in range(1, args.trials + 1)]
            configs.append({'exp': 'e4', 'tag': f'e4_b{buf}',
                            'net': ['--bw', str(BW), '--delay', f'{DELAY_MS}ms',
                                    '--buf', buf],
                            'pings': [('snd0', 'rcv0')], 'trials': trials})
    if 'e5' in args.exp:
        for loss in args.loss:
            trials = [[('snd0', 'rcv0', algo, f'e5_l{loss}_{algo}_t{t}')]
                      for algo in ALGOS for t in range(1, args.trials + 1)]
            configs.append({'exp': 'e5', 'tag': f'e5_l{loss}',
                            'net': ['--bw', str(BW), '--delay', f'{DELAY_MS}ms',
                                    '--buf', '1', '--loss', loss],
                            'pings': [('snd0', 'rcv0')], 'trials': trials})
    return configs


def paths_for(exp, stem):
    d = os.path.join(DATA_DIR, exp)
    return os.path.join(d, f'{stem}.json'), os.path.join(d, f'{stem}_ss.txt')


def main():
    ap = argparse.ArgumentParser(description='Run E3-E5 on the dumbbell')
    ap.add_argument('--exp', nargs='+', default=['e3', 'e4', 'e5'],
                    choices=['e3', 'e4', 'e5'])
    ap.add_argument('--trials', type=int, default=5)
    ap.add_argument('--duration', type=int, default=60, help='seconds per run')
    ap.add_argument('--delay1', nargs='+', default=DEFAULTS['delay1'],
                    help='E3 one-way delays for snd1 in ms (snd0 is 10)')
    ap.add_argument('--buf', nargs='+', default=DEFAULTS['buf'],
                    help='E4 buffer sizes in BDP')
    ap.add_argument('--loss', nargs='+', default=DEFAULTS['loss'],
                    help='E5 loss rates in percent')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    configs = plan(args)
    todo = sum(1 for c in configs for tr in c['trials']
               if not all(done(*paths_for(c['exp'], f[3])) for f in tr))
    est_min = todo * (args.duration + SETTLE_S + 3) / 60
    print(f'{todo} trials to run (existing files skipped), '
          f'about {est_min:.0f} min')
    for c in configs:
        print(f"  {c['tag']:<12} dumbbell.py {' '.join(c['net'])}  "
              f"({len(c['trials'])} trials)")
    if args.dry_run or todo == 0:
        return

    if os.geteuid() != 0:
        sys.exit('mininet needs root: run with sudo')
    from mininet.clean import cleanup
    from mininet.log import setLogLevel
    import dumbbell
    setLogLevel('warning')

    for c in configs:
        pending = [tr for tr in c['trials']
                   if not all(done(*paths_for(c['exp'], f[3])) for f in tr)]
        if not pending:
            continue
        os.makedirs(os.path.join(DATA_DIR, c['exp']), exist_ok=True)
        print(f"\n=== {c['tag']}: dumbbell.py {' '.join(c['net'])}")
        cleanup()
        net = dumbbell.build_net(dumbbell.parse_args(c['net']))
        try:
            time.sleep(1)
            for snd, rcv in c['pings']:
                ping(net, snd, rcv, os.path.join(
                    DATA_DIR, c['exp'], f"{c['tag']}_ping_{snd}.txt"))
            tc = net.get('s1').cmd('tc qdisc show dev s1-eth1')
            with open(os.path.join(DATA_DIR, c['exp'],
                                   f"{c['tag']}_tc_qdisc.txt"), 'w') as f:
                f.write(tc)
            for i, tr in enumerate(pending, 1):
                flows = [(s, r, a, *paths_for(c['exp'], stem))
                         for s, r, a, stem in tr]
                print(f'  [{i}/{len(pending)}] ' +
                      ', '.join(os.path.basename(f[3]) for f in flows))
                run_trial(net, flows, args.duration)
        finally:
            dumbbell.stop_net(net)
    print('\ndone. now run: python3 analyze_e3.py; python3 analyze_e4.py; '
          'python3 analyze_e5.py')


if __name__ == '__main__':
    main()
