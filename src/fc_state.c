#include "fc_state.h"

struct fc_state fc_init(struct fc_config cfg)
{
	struct fc_state s = {
		.cfg = cfg,
		.button_down = false,
		.deep_fired = false,
		.pressure = 0,
		.peak = 0,
	};
	return s;
}

static int rearm_below(const struct fc_config *cfg)
{
	/* A hysteresis as large as the threshold must not re-arm at 0 or
	 * below, or an untouched pad would fire on every click. */
	int below = cfg->deep_threshold - cfg->hysteresis;

	return below > 0 ? below : 0;
}

static struct fc_state check_deep(struct fc_state s, unsigned *out)
{
	if (!s.button_down)
		return s;
	if (!s.deep_fired && s.pressure >= s.cfg.deep_threshold) {
		s.deep_fired = true;
		*out |= FC_PLAY_DEEP | FC_FIRE;
	} else if (s.deep_fired && s.pressure < rearm_below(&s.cfg)) {
		s.deep_fired = false; /* re-arm while still clicked */
	}
	return s;
}

struct fc_state fc_on_button(struct fc_state s, bool down, unsigned *out)
{
	*out = FC_NONE;
	if (down == s.button_down)
		return s;
	s.button_down = down;
	if (down) {
		s.peak = s.pressure;
		*out |= FC_PLAY_PRESS;
		return check_deep(s, out);
	}
	s.deep_fired = false;
	*out |= FC_PLAY_RELEASE;
	return s;
}

struct fc_state fc_on_pressure(struct fc_state s, int pressure, unsigned *out)
{
	*out = FC_NONE;
	s.pressure = pressure;
	if (s.button_down && pressure > s.peak)
		s.peak = pressure;
	return check_deep(s, out);
}
