/* Pure force-click state machine: no I/O, unit-testable. */
#ifndef FC_STATE_H
#define FC_STATE_H

#include <stdbool.h>

enum fc_action {
	FC_NONE = 0,
	FC_PLAY_PRESS = 1 << 0,   /* normal click-down haptic */
	FC_PLAY_RELEASE = 1 << 1, /* normal click-up haptic */
	FC_PLAY_DEEP = 1 << 2,    /* second, stronger haptic */
	FC_FIRE = 1 << 3,         /* run the force-click action */
};

struct fc_config {
	int deep_threshold; /* ABS_PRESSURE value that triggers a deep press */
	int hysteresis;     /* pressure must drop this far below to re-arm */
};

struct fc_state {
	struct fc_config cfg;
	bool button_down;
	bool deep_fired;
	int pressure;
	int peak; /* peak pressure of the current click, for calibration */
};

struct fc_state fc_init(struct fc_config cfg);

/* Each returns the new state; actions to perform go to *out (bitmask). */
struct fc_state fc_on_button(struct fc_state s, bool down, unsigned *out);
struct fc_state fc_on_pressure(struct fc_state s, int pressure, unsigned *out);

#endif
