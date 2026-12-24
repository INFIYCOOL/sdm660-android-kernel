#!/usr/bin/env python3
"""Host-test the prepared kernel's quota match. Optionally compare an ACK source."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def match_function(source, name):
    body = re.search(r"^static bool\nquota_mt2\(.*?^}", source.read_text(), re.M | re.S)
    if body is None:
        raise ValueError(f"quota_mt2 not found in {source}")
    return body.group().replace("quota_mt2(", f"{name}(", 1)


stubs = """
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
typedef uint64_t u64;
enum { XT_QUOTA_INVERT=1, XT_QUOTA_GROW=2, XT_QUOTA_PACKET=4, XT_QUOTA_NO_CHANGE=8 };
struct xt_quota_counter { u64 quota; };
struct xt_quota_mtinfo2 { unsigned flags; struct xt_quota_counter *master; };
struct sk_buff { unsigned len; };
struct xt_action_param { struct xt_quota_mtinfo2 *matchinfo; };
static unsigned notifications;
#define spin_lock_bh(...) ((void)0)
#define spin_unlock_bh(...) ((void)0)
#define quota2_log(...) (++notifications)
"""
cases = """
static void check(unsigned flags, u64 start, unsigned len, bool match, u64 end, unsigned logs)
{
    struct xt_quota_counter counter = { start };
    struct xt_quota_mtinfo2 rule = { flags, &counter };
    struct xt_action_param par = { &rule };
    struct sk_buff skb = { len };
    notifications = 0;
    assert(port_match(&skb, &par) == match);
    assert(counter.quota == end && notifications == logs);
}
int main(void)
{
    check(XT_QUOTA_GROW | XT_QUOTA_INVERT, 3, 2, true, 5, 0);
    check(XT_QUOTA_GROW | XT_QUOTA_INVERT | XT_QUOTA_NO_CHANGE, 3, 2, true, 3, 0);
    check(XT_QUOTA_NO_CHANGE, 3, 2, true, 3, 0);
    check(XT_QUOTA_NO_CHANGE, 3, 3, false, 0, 1);
    check(XT_QUOTA_NO_CHANGE | XT_QUOTA_INVERT, 3, 4, true, 0, 1);
    check(XT_QUOTA_NO_CHANGE, 0, 3, false, 0, 0);
    check(XT_QUOTA_PACKET, 2, 64, true, 1, 0);
"""
compare = """
    const u64 starts[] = {0, 1, 63, 64, 65, 1ULL << 32};
    const unsigned lengths[] = {0, 1, 64, 1500};
    for (unsigned flags = 0; flags < 16; ++flags) {
        for (unsigned i = 0; i < sizeof(starts)/sizeof(*starts); ++i) {
            for (unsigned j = 0; j < sizeof(lengths)/sizeof(*lengths); ++j) {
                struct xt_quota_counter a = {starts[i]}, b = a;
                struct xt_quota_mtinfo2 ra = {flags, &a}, rb = {flags, &b};
                struct xt_action_param pa = {&ra}, pb = {&rb};
                for (unsigned k = 0; k < 4; ++k) {
                    struct sk_buff skb = {lengths[(j+k)%4]};
                    notifications = 0;
                    bool result = port_match(&skb, &pa);
                    unsigned logs = notifications;
                    notifications = 0;
                    assert(result == ack_match(&skb, &pb));
                    assert(a.quota == b.quota && logs == notifications);
                }
            }
        }
    }
"""
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
parser.add_argument("--reference", type=Path)
args = parser.parse_args()
program = stubs + match_function(args.source, "port_match")
if args.reference:
    program += match_function(args.reference, "ack_match")
program += cases + (compare if args.reference else "") + "return 0; }"
with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / "check"
    flags = ["-std=c11", "-Wall", "-Wextra"]
    # ACK compares an int packet charge with a u64 quota. Preserve its source
    # and show its warning in optional comparisons. The port builds warning-free.
    if not args.reference:
        flags.append("-Werror")
    subprocess.run(["cc", *flags, "-x", "c", "-", "-o", binary],
                   input=program, text=True, check=True)
    subprocess.run([binary], check=True)
print("Quota2 accounting checks passed")
