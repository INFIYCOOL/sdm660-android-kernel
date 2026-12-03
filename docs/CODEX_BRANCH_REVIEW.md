# Review of branch mainline-android-port (3 commits, 2026-12-02, author INFIYCOOL; not merged, no pull request)

Read-only review of the diffs. Nothing was built or booted.

| Commit | What it does | Verdict |
|---|---|---|
| 92f47e2 Protect per-UID accounting lookups | In uid_sys_stats (patch 0002): always look the uid entry up instead of reusing a cached pointer across lock releases (use-after-free risk); rewrite uid_remove_write to walk buckets under the bucket lock instead of locking only uid_start in a loop; kmalloc GFP_KERNEL -> GFP_ATOMIC in the exit probe | Sound. The uid locks are spinlocks and the sched_process_exit tracepoint runs with preemption disabled, so the original GFP_KERNEL allocation (from the first port) was a real bug. The lock_uid_by_bkt helpers it uses exist in the patch. All five patches apply cleanly to a fresh qcom-sdm660-7.2.y tree |
| 97aad2c Cross-compile and verify ARM64 init | build-kernel.yml uses aarch64-linux-gnu-gcc; both workflows run readelf and require Machine: AArch64 | Good, same fix as before plus a CI guard |
| 7626956 Report internal eMMC partition visibility | init reads /sys/class/block (read-only) and prints whether system/vendor/super/userdata partitions are visible on the eMMC | Read-only, safe. Uses the device "type" file to separate eMMC from SD, the same method the SD-card log saving in v11 relies on |

Recommendation: merge the branch into main (open a pull request; this connector is read-only) before applying v11, since v11 is a patch on top of it.

**Status after review:** merged into `main` as a fast-forward (`7626956`) on 2026-12-03, then v11
was applied on top. No pull request was opened; the branch was the maintainer's own work.
