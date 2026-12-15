#include "haptics.h"

#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <linux/input.h>

#ifndef FF_HAPTIC
#error "linux/input.h too old: FF_HAPTIC needs kernel headers >= 6.18"
#endif

int haptic_upload(int fd, unsigned short usage, int intensity_pct)
{
	struct ff_effect e;

	if (intensity_pct < 0 || intensity_pct > 100)
		return -EINVAL;
	memset(&e, 0, sizeof(e));
	e.type = FF_HAPTIC;
	e.id = -1;
	e.u.haptic.hid_usage = usage;
	e.u.haptic.intensity = (unsigned short)intensity_pct;
	if (ioctl(fd, EVIOCSFF, &e) < 0)
		return -errno;
	return e.id;
}

int haptic_play(int fd, int id)
{
	struct input_event ev;
	ssize_t n;

	if (id < 0 || id > UINT16_MAX)
		return -EINVAL;
	memset(&ev, 0, sizeof(ev));
	ev.type = EV_FF;
	ev.code = (unsigned short)id;
	ev.value = 1;
	n = write(fd, &ev, sizeof(ev));
	if (n != (ssize_t)sizeof(ev))
		return -(n < 0 ? errno : EIO);
	return 0;
}

void haptic_erase(int fd, int id)
{
	if (id >= 0)
		ioctl(fd, EVIOCRMFF, id);
}
