/* forceclick: macOS-style "force click" for haptic pressure-pad trackpads.
 *
 * Watches a pressure-pad touchpad; while the button is held and pressure
 * crosses a threshold, runs a command and optionally plays a second haptic
 * bump. The firmware keeps handling normal clicks: uploading any haptic
 * effect hands clicking to the host (no BTN_LEFT at all), so the optional
 * bump only takes over for the few ms it needs, then erases the effect. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <getopt.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>
#include <linux/input.h>

#include "fc_state.h"
#include "haptics.h"

#define BITS_PER_LONG (sizeof(long) * 8)
#define NLONGS(x) (((x) + BITS_PER_LONG - 1) / BITS_PER_LONG)
#define TEST_BIT(bit, arr) (((arr)[(bit) / BITS_PER_LONG] >> ((bit) % BITS_PER_LONG)) & 1UL)

#ifndef INPUT_PROP_PRESSUREPAD
#define INPUT_PROP_PRESSUREPAD 0x07
#endif

struct options {
	const char *device;
	const char *exec_cmd;
	int threshold;
	int hysteresis;
	int deep_pct;
	bool bump;
	bool calibrate;
	bool verbose;
};

static volatile sig_atomic_t running = 1;

static void on_signal(int sig)
{
	(void)sig;
	running = 0;
}

static void usage(const char *argv0)
{
	fprintf(stderr,
		"usage: %s [options]\n"
		"  -d DEV   event device (default: auto-detect pressure pad)\n"
		"  -t N     deep-press pressure threshold (default 480, max 6000)\n"
		"  -H N     hysteresis before re-arming (default 100, max 6000)\n"
		"  -b       play a second haptic bump on deep press (experimental)\n"
		"  -P PCT   deep press bump intensity 0-100 (default 100)\n"
		"  -e CMD   shell command to run on deep press\n"
		"  -c       calibrate: only print peak pressure per click\n"
		"  -v       verbose\n",
		argv0);
}

static int parse_int(const char *s, int lo, int hi, const char *what)
{
	char *end;
	long v;

	errno = 0;
	v = strtol(s, &end, 10);
	if (errno || *end || v < lo || v > hi) {
		fprintf(stderr, "invalid %s '%s' (expected %d-%d)\n", what, s, lo, hi);
		exit(EXIT_FAILURE);
	}
	return (int)v;
}

static struct options parse_args(int argc, char **argv)
{
	struct options o = {
		.device = NULL, .exec_cmd = NULL, .threshold = 480,
		.hysteresis = 100, .deep_pct = 100, .bump = false,
		.calibrate = false, .verbose = false,
	};
	int c;

	while ((c = getopt(argc, argv, "d:t:H:P:e:bcvh")) != -1) {
		switch (c) {
		case 'd': o.device = optarg; break;
		case 't': o.threshold = parse_int(optarg, 1, 6000, "threshold"); break;
		case 'H': o.hysteresis = parse_int(optarg, 0, 6000, "hysteresis"); break;
		case 'P': o.deep_pct = parse_int(optarg, 0, 100, "intensity"); break;
		case 'e': o.exec_cmd = optarg; break;
		case 'b': o.bump = true; break;
		case 'c': o.calibrate = true; break;
		case 'v': o.verbose = true; break;
		default: usage(argv[0]); exit(c == 'h' ? EXIT_SUCCESS : EXIT_FAILURE);
		}
	}
	return o;
}

static bool is_haptic_pressurepad(int fd)
{
	unsigned long props[NLONGS(INPUT_PROP_CNT)] = { 0 };
	unsigned long ff[NLONGS(FF_CNT)] = { 0 };

	if (ioctl(fd, EVIOCGPROP(sizeof(props)), props) < 0)
		return false;
	if (ioctl(fd, EVIOCGBIT(EV_FF, sizeof(ff)), ff) < 0)
		return false;
	return TEST_BIT(INPUT_PROP_PRESSUREPAD, props) && TEST_BIT(FF_HAPTIC, ff);
}

/* Write access is only needed to upload haptic effects (-b). */
static int open_node(const char *path, bool writable)
{
	int fd = open(path, (writable ? O_RDWR : O_RDONLY) | O_CLOEXEC);

	if (fd < 0 && writable)
		fd = open(path, O_RDONLY | O_CLOEXEC);
	return fd;
}

static int open_device(const char *path, bool writable)
{
	DIR *dir;
	struct dirent *de;
	char buf[300];
	int fd;

	if (path)
		return open_node(path, writable);
	dir = opendir("/dev/input");
	if (!dir)
		return -1;
	while ((de = readdir(dir))) {
		size_t len = strlen(de->d_name);

		/* event12, but not event12_backup. */
		if (len < 6 || strncmp(de->d_name, "event", 5) ||
		    strspn(de->d_name + 5, "0123456789") != len - 5)
			continue;
		if (snprintf(buf, sizeof(buf), "/dev/input/%s", de->d_name) >=
		    (int)sizeof(buf))
			continue;
		fd = open_node(buf, writable);
		if (fd < 0)
			continue;
		if (is_haptic_pressurepad(fd)) {
			closedir(dir);
			return fd;
		}
		close(fd);
	}
	closedir(dir);
	errno = ENODEV;
	return -1;
}

static void run_command(const char *cmd)
{
	pid_t pid = fork();

	if (pid == 0) {
		/* An ignored SIGCHLD survives exec: the command and everything it
		 * starts would get ECHILD from wait() (gawk spins, wayfreeze fails). */
		signal(SIGCHLD, SIG_DFL);
		setsid();
		execl("/bin/sh", "sh", "-c", cmd, (char *)NULL);
		_exit(127);
	}
	if (pid < 0)
		perror("fork");
}

/* Momentary takeover: upload -> play -> wait for the worker -> erase.
 * Erasing the last effect hands clicking back to the firmware. */
static void deep_bump(int fd, int pct)
{
	const struct timespec wait = { .tv_sec = 0, .tv_nsec = 60 * 1000 * 1000 };
	int id = haptic_upload(fd, HAPTIC_PRESS, pct);

	if (id < 0) {
		fprintf(stderr, "haptic upload failed: %s\n", strerror(-id));
		return;
	}
	if (haptic_play(fd, id) == 0)
		nanosleep(&wait, NULL); /* erase before playback would cancel it */
	haptic_erase(fd, id);
}

static void perform(int fd, unsigned actions, const struct options *o,
		    const struct fc_state *s)
{
	if (actions & FC_FIRE) {
		if (o->verbose || o->calibrate)
			printf("deep press (pressure %d)\n", s->pressure);
		if (!o->calibrate) {
			if (o->bump)
				deep_bump(fd, o->deep_pct);
			if (o->exec_cmd)
				run_command(o->exec_cmd);
		}
	}
	if ((actions & FC_PLAY_RELEASE) && (o->verbose || o->calibrate))
		printf("click peak pressure %d\n", s->peak);
	fflush(stdout);
}

static int event_loop(int fd, const struct options *o)
{
	struct fc_config cfg = { .deep_threshold = o->threshold, .hysteresis = o->hysteresis };
	struct fc_state s = fc_init(cfg);
	struct input_event ev;
	unsigned actions;
	ssize_t n;

	while (running) {
		n = read(fd, &ev, sizeof(ev));
		if (n < 0 && errno == EINTR)
			continue;
		if (n != (ssize_t)sizeof(ev)) {
			if (n == 0)
				fprintf(stderr, "touchpad went away\n");
			else if (n < 0)
				perror("read");
			else
				fprintf(stderr, "short read from touchpad\n");
			return -1;
		}
		if (ev.type == EV_SYN)
			continue;
		actions = FC_NONE;
		if (ev.type == EV_KEY && ev.code == BTN_LEFT) {
			if (o->verbose)
				printf("button %s\n", ev.value ? "down" : "up");
			s = fc_on_button(s, ev.value != 0, &actions);
		} else if (ev.type == EV_ABS && ev.code == ABS_PRESSURE) {
			s = fc_on_pressure(s, ev.value, &actions);
			if (o->verbose && actions == FC_NONE &&
			    ev.value >= o->threshold)
				printf("pressure %d (threshold %d)\n", ev.value,
				       o->threshold);
		}
		if (actions)
			perform(fd, actions, o, &s);
	}
	return 0;
}

int main(int argc, char **argv)
{
	struct options o = parse_args(argc, argv);
	struct sigaction sa;
	int fd, rc;

	memset(&sa, 0, sizeof(sa));
	sa.sa_handler = on_signal; /* no SA_RESTART: read() returns EINTR */
	sigaction(SIGINT, &sa, NULL);
	sigaction(SIGTERM, &sa, NULL);
	signal(SIGCHLD, SIG_IGN); /* reap --exec children (reset in the child) */

	fd = open_device(o.device, o.bump && !o.calibrate);
	if (fd < 0) {
		fprintf(stderr, "cannot open touchpad: %s\n", strerror(errno));
		return EXIT_FAILURE;
	}
	if (!is_haptic_pressurepad(fd)) {
		fprintf(stderr, "device is not a haptic pressure pad\n");
		close(fd);
		return EXIT_FAILURE;
	}
	if (o.verbose)
		fprintf(stderr, "running, threshold %d%s\n", o.threshold,
			o.calibrate ? " (calibrate)" : "");
	rc = event_loop(fd, &o);
	close(fd);
	return rc ? EXIT_FAILURE : EXIT_SUCCESS;
}
