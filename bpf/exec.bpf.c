/* Reports every program started from a login session, with what is needed to
 * tell how it got there. Everything is read here, at exec time: looking it up
 * in /proc afterwards would miss short-lived commands. */
#include <linux/bpf.h>
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_tracing.h>
#include <bpf/bpf_core_read.h>
#include "event.h"

/* Only the fields used; CO-RE relocates them to the running kernel's layout. */
#pragma clang attribute push(__attribute__((preserve_access_index)), apply_to = record)
typedef struct { __u32 val; } kuid_t;
struct mm_struct {
	unsigned long arg_start, arg_end, env_start, env_end;
};
struct task_struct {
	int tgid;
	__u64 start_time;
	kuid_t loginuid;
	struct mm_struct *mm;
	struct task_struct *real_parent;
	struct task_struct *group_leader;
};
struct linux_binprm {
	const char *filename;
};
#pragma clang attribute pop

struct {
	__uint(type, BPF_MAP_TYPE_RINGBUF);
	__uint(max_entries, 8 * 1024 * 1024);
} events SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
	__uint(max_entries, 1);
	__type(key, __u32);
	__type(value, struct event);
} scratch SEC(".maps");

struct {
	__uint(type, BPF_MAP_TYPE_ARRAY);
	__uint(max_entries, 1);
	__type(key, __u32);
	__type(value, __u64);
} dropped SEC(".maps");

static __always_inline void identify(struct proc_id *id, struct task_struct *task)
{
	id->pid = BPF_CORE_READ(task, tgid);
	id->start = BPF_CORE_READ(task, group_leader, start_time);
}

SEC("tp_btf/sched_process_exec")
int BPF_PROG(on_exec, struct task_struct *task, int old_pid, struct linux_binprm *bprm)
{
	__u32 zero = 0;
	__u32 loginuid = BPF_CORE_READ(task, loginuid.val);

	/* Never logged in: system services and nix's build users. */
	if (loginuid == (__u32)-1)
		return 0;

	struct event *e = bpf_map_lookup_elem(&scratch, &zero);
	if (!e)
		return 0;

	identify(&e->self, task);
	e->loginuid = loginuid;
	e->n_ancestors = 0;

	struct task_struct *p = task;
	for (int i = 0; i < MAX_ANCESTORS; i++) {
		p = BPF_CORE_READ(p, real_parent);
		if (!p || BPF_CORE_READ(p, tgid) <= 1)
			break;
		identify(&e->ancestors[i], p);
		e->n_ancestors = i + 1;
	}

	bpf_probe_read_kernel_str(e->filename, sizeof(e->filename), BPF_CORE_READ(bprm, filename));

	struct mm_struct *mm = BPF_CORE_READ(task, mm);
	unsigned long start = BPF_CORE_READ(mm, arg_start);
	__u64 len = BPF_CORE_READ(mm, arg_end) - start;
	if (len > ARGS_LEN)
		len = ARGS_LEN;
	e->args_len = bpf_probe_read_user(e->args, len, (void *)start) ? 0 : len;

	start = BPF_CORE_READ(mm, env_start);
	len = BPF_CORE_READ(mm, env_end) - start;
	if (len > ENV_LEN)
		len = ENV_LEN;
	if (bpf_probe_read_user(e->env, len, (void *)start))
		len = 0;
	e->env_len = len;

	if (bpf_ringbuf_output(&events, e, offsetof(struct event, env) + len, 0)) {
		__u64 *n = bpf_map_lookup_elem(&dropped, &zero);
		if (n)
			__sync_fetch_and_add(n, 1);
	}
	return 0;
}

char LICENSE[] SEC("license") = "GPL";
