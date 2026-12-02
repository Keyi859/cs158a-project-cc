#!/usr/bin/env python3
# CS 158A - CC project
# Builds the dumbbell topology (snd0/snd1 -> s1 -> s2 -> rcv0/rcv1) and opens
# the mininet CLI.
#
# run with:
#   sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1
#   sudo python3 dumbbell.py --bw 50 --delay 10ms --delay1 40ms --buf 1   (E3)
#   sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1 --loss 0.1      (E5)
#
# run_experiments.py imports this file and uses build_net() directly.

import argparse
import re

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import setLogLevel, info
from mininet.net import Mininet
from mininet.node import OVSBridge
from mininet.topo import Topo

MTU_BYTES = 1500
# netem limit for the sender links. needs to be big so the delay line there
# never drops anything, we only want drops at the bottleneck
ACCESS_QUEUE_PKTS = 10000

# don't change these, the commands in the handout use these IPs
HOSTS = {
    'snd0': '10.0.0.1/24',
    'snd1': '10.0.0.2/24',
    'rcv0': '10.0.0.101/24',
    'rcv1': '10.0.0.102/24',
}


def parse_delay_ms(delay):
    # '10ms' -> 10.0, '0.5s' -> 500.0, plain number is treated as ms
    m = re.fullmatch(r'\s*([0-9]*\.?[0-9]+)\s*(us|ms|s)?\s*', str(delay))
    if not m:
        raise ValueError(f'cannot parse delay {delay!r} (use e.g. 10ms)')
    value, unit = float(m.group(1)), (m.group(2) or 'ms')
    return value * {'us': 1e-3, 'ms': 1.0, 's': 1e3}[unit]


def bdp_packets(bw_mbps, rtt_ms):
    # BDP = C * RTT_min, converted to 1500 byte packets
    bdp_bits = bw_mbps * 1e6 * (rtt_ms / 1e3)
    return bdp_bits / (MTU_BYTES * 8)


def buffer_packets(buf_bdp, bdp_pkts):
    # max_queue_size is in packets so we convert --buf (BDP units) here.
    # 50 Mbps, 20 ms -> BDP is 83.3 pkts -> B = 83 for --buf 1
    return max(1, int(buf_bdp * bdp_pkts))


class DumbbellTopo(Topo):

    def build(self, bw, delay, delay1, buf_pkts, loss):
        s1 = self.addSwitch('s1')
        s2 = self.addSwitch('s2')

        # add the bottleneck first so it ends up as s1-eth1 (validation runs
        # tc qdisc show dev s1-eth1).
        # params1 = s1 side, this is where data goes out so the loss goes here.
        # params2 = s2 side (ACKs), same rate/buffer but no loss
        bottleneck = {'bw': bw, 'max_queue_size': buf_pkts}
        data_side = dict(bottleneck)
        if loss > 0:
            data_side['loss'] = loss
        self.addLink(s1, s2, cls=TCLink,
                     params1=data_side, params2=dict(bottleneck))

        # delay goes on the sender links, NOT the bottleneck. mininet uses the
        # same netem qdisc for delay and the queue limit, so putting delay on
        # the bottleneck would make B smaller than we set it.
        # TCLink adds the delay both ways so RTT_min = 2*d
        snd0 = self.addHost('snd0', ip=HOSTS['snd0'])
        snd1 = self.addHost('snd1', ip=HOSTS['snd1'])
        self.addLink(snd0, s1, cls=TCLink,
                     delay=delay, max_queue_size=ACCESS_QUEUE_PKTS)
        self.addLink(snd1, s1, cls=TCLink,
                     delay=delay1, max_queue_size=ACCESS_QUEUE_PKTS)

        # receiver links are just normal links
        rcv0 = self.addHost('rcv0', ip=HOSTS['rcv0'])
        rcv1 = self.addHost('rcv1', ip=HOSTS['rcv1'])
        self.addLink(s2, rcv0)
        self.addLink(s2, rcv1)


def disable_offloads(net):
    # turn off TSO/GSO/GRO everywhere. otherwise netem counts 64KB
    # super packets instead of 1500B ones and the cwnd plots get weird.
    # has to happen before any traffic
    for node in net.hosts + net.switches:
        for intf in node.intfList():
            if intf.name == 'lo':
                continue
            node.cmd(f'ethtool -K {intf.name} tso off gso off gro off')


def configure_tcp(net):
    # turn off the tcp metrics cache so ssthresh from one trial doesn't
    # carry over to the next one
    for host in net.hosts:
        host.cmd('sysctl -qw net.ipv4.tcp_no_metrics_save=1')
        host.cmd('ip tcp_metrics flush all 2>/dev/null')


def start_iperf_servers(net):
    for name in ('rcv0', 'rcv1'):
        net.get(name).cmd('iperf3 -s -D')


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Dumbbell topology for the CC study')
    p.add_argument('--bw', type=float, default=50,
                   help='bottleneck capacity C in Mbps (10-100), default 50')
    p.add_argument('--delay', default='10ms',
                   help="one-way delay d on snd0's link, default 10ms (RTT_min = 2d)")
    p.add_argument('--delay1', default=None,
                   help="one-way delay d1 on snd1's link, default = --delay")
    p.add_argument('--buf', type=float, default=1,
                   help='bottleneck buffer B in units of BDP, e.g. 0.1, 1, 4')
    p.add_argument('--loss', type=float, default=0,
                   help='random loss on s1->s2 in percent (0.1 = p of 0.001)')
    args = p.parse_args(argv)
    if args.delay1 is None:
        args.delay1 = args.delay
    return args


def describe(args):
    # returns (RTT_min in ms, BDP in pkts, B in pkts)
    # BDP is based on snd0's RTT
    rtt_ms = 2 * parse_delay_ms(args.delay)
    bdp = bdp_packets(args.bw, rtt_ms)
    return rtt_ms, bdp, buffer_packets(args.buf, bdp)


def build_net(args):
    rtt_ms, bdp, buf_pkts = describe(args)
    topo = DumbbellTopo(bw=args.bw, delay=args.delay, delay1=args.delay1,
                        buf_pkts=buf_pkts, loss=args.loss)
    # OVSBridge works as a normal learning switch so we don't need a controller
    net = Mininet(topo=topo, link=TCLink, switch=OVSBridge,
                  controller=None, autoSetMacs=True)
    net.start()
    disable_offloads(net)
    configure_tcp(net)
    start_iperf_servers(net)

    info('\n')
    info(f'*** C        = {args.bw:g} Mbps\n')
    info(f'*** RTT_min  = {rtt_ms:g} ms (snd0, configured: 2 x {args.delay});'
         f' snd1 RTT_min = {2 * parse_delay_ms(args.delay1):g} ms\n')
    info(f'*** BDP      = {bdp:.1f} packets ({bdp * MTU_BYTES / 1e3:.1f} KB)\n')
    info(f'*** B        = {buf_pkts} packets ({args.buf:g} x BDP)\n')
    if args.loss > 0:
        info(f'*** loss     = {args.loss:g}% on s1->s2 (p = {args.loss / 100:g})\n')
    info('*** Measure the real RTT_min with: snd0 ping -c 10 10.0.0.101\n\n')
    return net


def stop_net(net):
    for name in ('rcv0', 'rcv1'):
        net.get(name).cmd('pkill iperf3')
    net.stop()


def main():
    setLogLevel('info')
    args = parse_args()
    net = build_net(args)
    try:
        CLI(net)
    finally:
        stop_net(net)


if __name__ == '__main__':
    main()
