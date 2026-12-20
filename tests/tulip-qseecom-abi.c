// SPDX-License-Identifier: GPL-2.0-only
/* Compare against the unmodified, pinned Xiaomi 4.19 UAPI, never a live TEE. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "qseecom.h"
#include "../compat/tulip/qseecom-abi.h"
#include "../compat/tulip/qseecom-modfd.h"

#if UINTPTR_MAX == UINT32_MAX
#define ABI(name) name##32
#else
#define ABI(name) name##64
#endif

#define SAME(a, b) _Static_assert((a) == (b), #a " differs from " #b)
#define FIELD(a, b, c, d) SAME(offsetof(struct a, b), offsetof(struct c, d))
SAME(ABI(TULIP_QSEE_LISTENER), QSEECOM_IOCTL_REGISTER_LISTENER_REQ);
SAME(ABI(TULIP_QSEE_CMD), QSEECOM_IOCTL_SEND_CMD_REQ);
SAME(ABI(TULIP_QSEE_MEM), QSEECOM_IOCTL_SET_MEM_PARAM_REQ);
SAME(TULIP_QSEE_VERSION, QSEECOM_IOCTL_GET_QSEOS_VERSION_REQ);
SAME(TULIP_QSEE_LOAD, QSEECOM_IOCTL_LOAD_APP_REQ);
SAME(TULIP_QSEE_QUERY, QSEECOM_IOCTL_APP_LOADED_QUERY_REQ);
SAME(TULIP_QSEE_UNREGISTER, QSEECOM_IOCTL_UNREGISTER_LISTENER_REQ);
SAME(TULIP_QSEE_RECEIVE, QSEECOM_IOCTL_RECEIVE_REQ);
SAME(TULIP_QSEE_RESPOND, QSEECOM_IOCTL_SEND_RESP_REQ);
SAME(TULIP_QSEE_UNLOAD, QSEECOM_IOCTL_UNLOAD_APP_REQ);
_Static_assert(_IOC_TYPE(TULIP_QSEE_UNLOAD) == QSEECOM_IOC_MAGIC &&
	       _IOC_NR(TULIP_QSEE_UNLOAD) == 9, "wrong UNLOAD_APP command");
_Static_assert(_IOC_DIR(TULIP_QSEE_UNLOAD) == _IOC_NONE &&
	       _IOC_SIZE(TULIP_QSEE_UNLOAD) == 0, "UNLOAD_APP takes no payload");
_Static_assert(TULIP_QSEE_UNLOAD != QSEECOM_IOCTL_UNLOAD_EXTERNAL_ELF_REQ,
	       "UNLOAD_APP must be distinct from UNLOAD_EXTERNAL_ELF");
FIELD(ABI(tulip_qsee_listener), base, qseecom_register_listener_req, virt_sb_base);
FIELD(ABI(tulip_qsee_listener), length, qseecom_register_listener_req, sb_size);
FIELD(ABI(tulip_qsee_mem), base, qseecom_set_sb_mem_param_req, virt_sb_base);
FIELD(ABI(tulip_qsee_mem), length, qseecom_set_sb_mem_param_req, sb_len);
FIELD(ABI(tulip_qsee_cmd), request_len, qseecom_send_cmd_req, cmd_req_len);
FIELD(ABI(tulip_qsee_cmd), response, qseecom_send_cmd_req, resp_buf);
FIELD(ABI(tulip_qsee_cmd), response_len, qseecom_send_cmd_req, resp_len);
FIELD(tulip_qsee_load, elf_class, qseecom_load_img_req, app_arch);
FIELD(tulip_qsee_load, id, qseecom_load_img_req, app_id);
FIELD(tulip_qsee_query, name, qseecom_qseos_app_load_query, app_name);
FIELD(tulip_qsee_query, id, qseecom_qseos_app_load_query, app_id);
FIELD(tulip_qsee_query, elf_class, qseecom_qseos_app_load_query, app_arch);

SAME(TULIP_QSEE_MAX_FDS, MAX_ION_FD);
SAME(ABI(TULIP_QSEE_MODCMD)(4), QSEECOM_IOCTL_SEND_MODFD_CMD_REQ);
SAME(ABI(TULIP_QSEE_MODCMD)(35), QSEECOM_IOCTL_SEND_MODFD_CMD_64_REQ);
SAME(ABI(TULIP_QSEE_MODREPLY)(21), QSEECOM_IOCTL_SEND_MODFD_RESP);
SAME(ABI(TULIP_QSEE_MODREPLY)(36), QSEECOM_IOCTL_SEND_MODFD_RESP_64);
FIELD(tulip_qsee_fd, offset, qseecom_ion_fd_info, cmd_buf_offset);
FIELD(ABI(tulip_qsee_modcmd), fds, qseecom_send_modfd_cmd_req, ifd_data);
FIELD(ABI(tulip_qsee_modreply), fds, qseecom_send_modfd_listener_resp, ifd_data);

static void test_modfd(void)
{
	struct tulip_qsee_fd fds[4] = { { 3, 0 }, { 4, 8 }, { -1, 0 }, { 0, 0 } };
	const unsigned int cmds[] = { ABI(TULIP_QSEE_MODCMD)(4), ABI(TULIP_QSEE_MODREPLY)(21),
				      ABI(TULIP_QSEE_MODCMD)(35), ABI(TULIP_QSEE_MODREPLY)(36) };

	for (unsigned int i = 0; i < 4; i++) {
		uint32_t width = i < 2 ? 4 : 8;

		fds[1].offset = 8;
		assert(!tulip_qsee_modfd_offsets(cmds[i], 8 + width, fds));
		assert(tulip_qsee_modfd_offsets(cmds[i], 7 + width, fds) == -EINVAL);
		fds[1].offset = width - 1;
		assert(tulip_qsee_modfd_offsets(cmds[i], 16, fds) == -EINVAL);
		fds[1].offset = UINT32_MAX - 1;
		assert(tulip_qsee_modfd_offsets(cmds[i], UINT32_MAX, fds) == -EINVAL);
	}
	assert(tulip_qsee_modfd_offsets(TULIP_QSEE_QUERY, 16, fds) == -ENOTTY);
	printf("PASS Xiaomi %zu-bit modified-fd command and reply layouts and offsets\n",
	       sizeof(void *) * 8);
}

static void test_dma_span(void)
{
	const uint64_t last_page = UINT64_C(0xfffff000);

	assert(!tulip_qsee_check_dma_span(last_page, 4096, 1, 4096, 32));
	assert(tulip_qsee_check_dma_span(last_page + 1, 4096, 1, 4096, 32) == -EOVERFLOW);
	assert(tulip_qsee_check_dma_span(UINT64_C(1) << 32, 1, 1, 1, 32) == -EOVERFLOW);
	assert(!tulip_qsee_check_dma_span(UINT64_C(1) << 32, 4096, 1, 4096, 64));
	assert(!tulip_qsee_check_dma_span(UINT64_MAX - 1, 2, 1, 2, 64));
	assert(tulip_qsee_check_dma_span(UINT64_MAX, 2, 1, 2, 64) == -EOVERFLOW);
	assert(tulip_qsee_check_dma_span(4096, 4095, 1, 4096, 64) == -EINVAL);
	assert(tulip_qsee_check_dma_span(4096, 4096, 1, 0, 64) == -EINVAL);
	assert(tulip_qsee_check_dma_span(4096, 4096, 0, 4096, 64) == -EINVAL);
	assert(tulip_qsee_check_dma_span(4096, 4096, 2, 4096, 64) == -EOPNOTSUPP);
	assert(tulip_qsee_check_dma_span(4096, 4096, 1, 4096, 48) == -EINVAL);
	/* The loader's allocation is page rounded. Only the registered window counts. */
	assert(!tulip_qsee_check_dma_span(4096, 0xb000, 1, 0xa080, 32));
	puts("PASS QSEECom single-span bounds for 32-bit and 64-bit transport addresses");
}

static void test_query_result(void)
{
	const struct tulip_qsee_query original = {
		.name = "keymaster64", .id = 99, .elf_class = 77,
	};
	struct tulip_qsee_query query = original;

	/* A miss or failed transport must not write caller-visible output. */
	assert(!tulip_qsee_query_result(&query, -ENOENT, 123, 2));
	assert(!tulip_qsee_query_result(&query, 0, 0, 1));
	assert(tulip_qsee_query_result(&query, -EBUSY, 123, 1) == -EBUSY);
	assert(tulip_qsee_query_result(&query, -EACCES, 0, 0) == -EACCES);
	assert(tulip_qsee_query_result(&query, -EEXIST, 123, 1) == -EIO);
	assert(tulip_qsee_query_result(&query, 1, 123, 1) == -EIO);
	assert(tulip_qsee_query_result(&query, 0, 123, 3) == -EINVAL);
	assert(!memcmp(&query, &original, sizeof(query)));
	for (uint32_t cls = 0; cls <= 2; cls++) {
		struct qseecom_qseos_app_load_query vendor;

		query = original;
		assert(tulip_qsee_query_result(&query, 0, 123, cls) == -EEXIST);
		memcpy(&vendor, &query, sizeof(vendor));
		assert(!strcmp(vendor.app_name, original.name));
		assert(vendor.app_id == 123 && vendor.app_arch == cls);
	}
	printf("PASS Xiaomi 4.19 %zu-bit APP_LOADED_QUERY return and copyout rules\n",
	       sizeof(void *) * 8);
}

static void test_apps(void)
{
	struct tulip_qsee_app out;
	struct tulip_qsee_query query = { .name = "keymaster", .id = 42, .elf_class = 99 };
	struct tulip_qsee_load load = {
		.name = "keymaster64", .fd = 0, .id = 99,
		.mdt_len = 256, .image_len = 4096, .elf_class = 2,
	};
	assert(!tulip_qsee_app_request(&out, TULIP_QSEE_QUERY, NULL, &query, 0));
	assert(!strcmp(out.name, "keymaster") && !out.elf_class && out.fd == -1);
	memset(query.name, 'a', sizeof(query.name));
	assert(tulip_qsee_app_request(&out, TULIP_QSEE_QUERY, NULL, &query, 0) == -EINVAL);
	query.name[63] = 0;
	assert(!tulip_qsee_app_request(&out, TULIP_QSEE_QUERY, NULL, &query, 0));
	query.name[0] = 0;
	assert(tulip_qsee_app_request(&out, TULIP_QSEE_QUERY, NULL, &query, 0) == -EINVAL);
	assert(!tulip_qsee_app_request(&out, TULIP_QSEE_LOAD, &load, NULL, 4096));
	assert(!strcmp(out.name, "keymaster64") && out.elf_class == 2 && out.fd == 0);
	assert(tulip_qsee_app_request(&out, TULIP_QSEE_LOAD, &load, NULL, 4095) == -EINVAL);
	load.mdt_len = 4097;
	assert(tulip_qsee_app_request(&out, TULIP_QSEE_LOAD, &load, NULL, 8192) == -EINVAL);
	load.mdt_len = 256;
	load.elf_class = 0;
	assert(tulip_qsee_app_request(&out, TULIP_QSEE_LOAD, &load, NULL, 4096) == -EINVAL);
	assert(out.elf_class == 2 && out.mdt_len == 256 && out.image_len == 4096);
	load.elf_class = 1;
	assert(!tulip_qsee_app_request(&out, TULIP_QSEE_LOAD, &load, NULL, 4096));
	assert(out.elf_class == 1);
	load.fd = -1;
	assert(tulip_qsee_app_request(&out, TULIP_QSEE_LOAD, &load, NULL, 4096) == -EINVAL);
	/* UNLOAD belongs to dispatch, never to the load/query decoder. */
	struct tulip_qsee_app saved = out;
	assert(tulip_qsee_app_request(&out, TULIP_QSEE_UNLOAD, &load, NULL, 4096) == -ENOTTY);
	assert(tulip_qsee_app_request(&out, QSEECOM_IOCTL_UNLOAD_APP_REQ, NULL, NULL, 0) == -ENOTTY);
	assert(!memcmp(&out, &saved, sizeof(out)));
}

#ifdef TULIP_TEST_DISPATCH
#include "tulip-qseecom-unload.h"
#endif

int main(void)
{
	struct tulip_qsee_window w = {0};
	union tulip_qsee_request in = {0};
	struct tulip_qsee_offsets out;
	uintptr_t base = UINTPTR_MAX - 8192;
	struct ABI(tulip_qsee_mem) mem = { .fd = 3, .base = base, .length = 4096 };

	test_modfd();
	test_dma_span();
	test_query_result();
	test_apps();
#ifdef TULIP_TEST_DISPATCH
	test_unload();
#endif
	in.ABI(mem) = mem;
	assert(tulip_qsee_window_init(&w, ABI(TULIP_QSEE_MEM), &in, 4095) == -EINVAL);
	assert(!tulip_qsee_window_init(&w, ABI(TULIP_QSEE_MEM), &in, 4096));
	assert(w.bits == sizeof(void *) * 8 && w.base == base && w.fd == 3);
	in.ABI(mem).base = UINTPTR_MAX - 12;
	assert(tulip_qsee_window_init(&w, ABI(TULIP_QSEE_MEM), &in, 4096) == -EINVAL);
	assert(w.base == base);
	in.ABI(cmd) = (struct ABI(tulip_qsee_cmd)){
		.request = base, .request_len = 64,
		.response = base + 64, .response_len = 4032,
	};
	assert(!tulip_qsee_command(&out, &w, ABI(TULIP_QSEE_CMD), &in));
	assert(out.request == 0 && out.response == 64 && out.response_len == 4032);
	assert(tulip_qsee_command(&out, &w, w.bits == 32 ? TULIP_QSEE_CMD64 : TULIP_QSEE_CMD32,
				  &in) == -ENOTTY);
	in.ABI(cmd).response++;
	assert(tulip_qsee_command(&out, &w, ABI(TULIP_QSEE_CMD), &in) == -EINVAL);
	in.ABI(cmd).response = base - 1;
	assert(tulip_qsee_command(&out, &w, ABI(TULIP_QSEE_CMD), &in) == -EINVAL);
	in.ABI(cmd).response = base + 64;
	in.ABI(cmd).request_len = UINT32_MAX;
	assert(tulip_qsee_command(&out, &w, ABI(TULIP_QSEE_CMD), &in) == -EINVAL);
	in.ABI(listener) = (struct ABI(tulip_qsee_listener)){
		.id = 7, .fd = 4, .base = base, .length = 4096,
	};
	assert(!tulip_qsee_window_init(&w, ABI(TULIP_QSEE_LISTENER), &in, 4096));
	assert(w.listener == 7 && w.fd == 4);
	assert(tulip_qsee_command(&out, &w, ABI(TULIP_QSEE_CMD), &in) == -EINVAL);
	printf("PASS Xiaomi 4.19 QSEECom %zu-bit layout and bounded shared buffers\n",
	       sizeof(void *) * 8);
	return 0;
}
