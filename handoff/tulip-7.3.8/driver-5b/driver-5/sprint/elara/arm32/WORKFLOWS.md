# Manual Neutron gate on tulip-driver-5b

Use the existing **bughunt-qemu** workflow at `.github/workflows/bughunt-qemu.yml` with ref `tulip-driver-5b` and Boolean `qseecom_only=true`. Leave `neutron_run` empty and both Android stage inputs false. The branch already contains the caller. This path needs no tag, release or default-branch edit if the default branch still has that dispatchable workflow.

This assessment uses local Git objects only. The integration ref was `c5e33b5e5dad5881faf30657b964bcff41a69a25`. The local remote-tracking default `origin/main` at `b3b51a8c5f9fd5e6ca92d2f5d1b406b6b9653c15` contains `bughunt-qemu.yml` with `workflow_dispatch`. The separate local `main` at `2c15b487a7c35c31a9bb350702f15d737fcc07c0` lacks that file. Live registration, enabled status and the remote branch tip were not queried. The selected ref must contain the caller added in `c5e33b5`. If the default-branch form lacks the branch-only input, specify it explicitly in the dispatch request for the selected ref. Omitting it selects the normal jobs.

## What the branch runs

The `qseecom` job calls `./.github/workflows/check-tulip-qseecom.yml` from the same commit with `full_link=true`. The three other jobs all require `!inputs.qseecom_only`. This skips artifact retrieval, the debug build and the guest jobs. Both workflows grant `contents: read`. Checkout disables credential persistence. The selected job has a 90-minute timeout and publishes no artifacts or release. It leaves `neutron_tag` empty, so the setup script chooses the latest toolchain. Record the actual Clang version in the log.

The gate independently installs both ARM GCC cross-compilers, static libc development packages and `qemu-user` on Ubuntu 24.04. The pinned host and two emulated ABI tests must pass before kernel preparation. It requires a fresh `linux-clang` tree, patch `0018`, and byte comparisons for the staged driver and ABI, buffer and modified-fd headers. Source preparation uses base `7932d6f404dee758d47fd428c8ea7867b3202fb6` and the checked stable deltas. Neutron setup checks the minimum LLVM version and uses `ARCH=arm64 LLVM=1`.

The log should show the ordinary defconfig with `CONFIG_TULIP_QSEECOM` disabled, then enabled after `olddefconfig`. Storage, `CC_IS_CLANG`, `SECURITY_SELINUX`, `DM_CRYPT`, `QCOM_SCM`, `QCOM_QSEECOM` and `COMPAT` are checked. Expect hashes of fresh `drivers/firmware/qcom/qcom_scm.o`, `drivers/misc/tulip-qseecom.o` and `vmlinux`, AArch64 EXEC or DYN, and defined text symbols `tulip_ioctl` and `tulip_km_version`. These checks do not establish runtime SELinux enforcement or device encryption readiness.

## Other workflow paths

* The standalone `check-tulip-qseecom.yml` exists only on the integration ref among the refs reviewed. A direct manual dispatch requires the workflow on the default branch. Its `workflow_call` entry is usable through the caller above.
* `build-kernel-neutron.yml` prepares the ordinary configuration and packages images and modules. It never opts into `CONFIG_TULIP_QSEECOM`. A successful ordinary run cannot establish a gated compile.
* `build-kernel.yml` offers GCC or analysis and also responds to version tags. Neither job calls the Neutron gate.

Local YAML checks verified the caller conditions, reusable inputs, permissions and six mandatory callee steps. Bash syntax checks passed for the five shell steps and the preparation, toolchain, storage and ABI scripts. No workflow was dispatched and no kernel was built.
