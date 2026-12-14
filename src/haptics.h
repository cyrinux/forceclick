/* FF_HAPTIC wrapper for the Asahi hid-apple-actuator driver. */
#ifndef HAPTICS_H
#define HAPTICS_H

/* Waveforms accepted by hid-apple-actuator (HID Haptics page usages). */
#define HAPTIC_PRESS 0x1006
#define HAPTIC_RELEASE 0x1007

/* Uploads an effect; returns its id (>= 0) or -errno.
 * The first upload switches the actuator to host-driven mode, which turns
 * off the firmware's own click haptic until all effects are erased (the
 * kernel erases them automatically when the fd is closed). */
int haptic_upload(int fd, unsigned short usage, int intensity_pct);
int haptic_play(int fd, int id);
void haptic_erase(int fd, int id);

#endif
