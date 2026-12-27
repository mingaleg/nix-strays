/* Loads the probe and copies its events to stdout, each preceded by its
 * length (u32, host order). usage: nix-strays-probe exec.bpf.o */
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <linux/types.h>
#include <bpf/bpf.h>
#include <bpf/libbpf.h>

static volatile sig_atomic_t stop;
static void on_signal(int sig) { (void)sig; stop = 1; }

static int on_event(void *ctx, void *data, size_t size)
{
	__u32 len = size;
	(void)ctx;
	if (fwrite(&len, sizeof(len), 1, stdout) != 1 || fwrite(data, size, 1, stdout) != 1)
		return -EPIPE;
	return 0;
}

int main(int argc, char **argv)
{
	if (argc != 2) {
		fprintf(stderr, "usage: %s exec.bpf.o\n", argv[0]);
		return 2;
	}
	signal(SIGINT, on_signal);
	signal(SIGTERM, on_signal);
	signal(SIGPIPE, SIG_IGN);

	struct bpf_object *obj = bpf_object__open_file(argv[1], NULL);
	if (!obj || bpf_object__load(obj)) {
		fprintf(stderr, "cannot load the probe\n");
		return 1;
	}
	struct bpf_program *prog = bpf_object__find_program_by_name(obj, "on_exec");
	if (!prog || !bpf_program__attach(prog)) {
		fprintf(stderr, "cannot attach the probe\n");
		return 1;
	}
	struct ring_buffer *rb =
		ring_buffer__new(bpf_object__find_map_fd_by_name(obj, "events"), on_event, NULL, NULL);
	if (!rb) {
		fprintf(stderr, "cannot open the ring buffer\n");
		return 1;
	}
	int dropped_fd = bpf_object__find_map_fd_by_name(obj, "dropped");
	__u64 reported = 0;
	fprintf(stderr, "watching program starts\n");
	while (!stop) {
		int n = ring_buffer__poll(rb, 1000);
		if (n < 0 && n != -EINTR)
			return 1;
		if (fflush(stdout))
			return 1;
		__u32 key = 0;
		__u64 dropped = 0;
		if (!bpf_map_lookup_elem(dropped_fd, &key, &dropped) && dropped != reported) {
			fprintf(stderr, "%llu events dropped so far\n", (unsigned long long)dropped);
			reported = dropped;
		}
	}
	return 0;
}
