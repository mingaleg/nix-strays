/* Shared between the probe and the loader; nix_strays/events.py mirrors it. */
#define MAX_ANCESTORS 24
#define FILENAME_LEN 256
#define ARGS_LEN 4096
/* The kernel limits a per-CPU map value, so the whole event, to 32 KiB. */
#define ENV_LEN 24576

struct proc_id {
	__u64 start; /* pids get reused; pid + start time does not */
	__u32 pid;
	__u32 pad;
};

struct event {
	struct proc_id self;
	__u32 loginuid;
	__u32 n_ancestors;
	__u32 args_len;
	__u32 env_len;
	struct proc_id ancestors[MAX_ANCESTORS]; /* nearest first */
	char filename[FILENAME_LEN];
	char args[ARGS_LEN];
	char env[ENV_LEN]; /* only env_len bytes of it are sent */
};
