#include <stdio.h>
#include <stdlib.h>

#include "../src/fc_state.h"

static int failures;

#define CHECK(cond)                                                        \
	do {                                                               \
		if (!(cond)) {                                             \
			fprintf(stderr, "%s:%d: FAIL %s\n", __FILE__,      \
				__LINE__, #cond);                          \
			failures++;                                        \
		}                                                          \
	} while (0)

static const struct fc_config CFG = { .deep_threshold = 1000, .hysteresis = 200 };

static void test_normal_click(void)
{
	unsigned a;
	struct fc_state s = fc_init(CFG);
	s = fc_on_pressure(s, 300, &a);
	CHECK(a == FC_NONE);
	s = fc_on_button(s, true, &a);
	CHECK(a == FC_PLAY_PRESS);
	s = fc_on_pressure(s, 600, &a);
	CHECK(a == FC_NONE);
	CHECK(s.peak == 600);
	s = fc_on_button(s, false, &a);
	CHECK(a == FC_PLAY_RELEASE);
}

static void test_deep_press_fires_once(void)
{
	unsigned a;
	struct fc_state s = fc_init(CFG);
	s = fc_on_button(s, true, &a);
	s = fc_on_pressure(s, 1000, &a);
	CHECK(a == (FC_PLAY_DEEP | FC_FIRE));
	s = fc_on_pressure(s, 1500, &a);
	CHECK(a == FC_NONE);
	s = fc_on_pressure(s, 900, &a); /* inside hysteresis band */
	CHECK(a == FC_NONE);
	s = fc_on_pressure(s, 1100, &a);
	CHECK(a == FC_NONE);
}

static void test_rearm_after_hysteresis(void)
{
	unsigned a;
	struct fc_state s = fc_init(CFG);
	s = fc_on_button(s, true, &a);
	s = fc_on_pressure(s, 1200, &a);
	s = fc_on_pressure(s, 700, &a); /* below 1000-200 */
	CHECK(!s.deep_fired);
	s = fc_on_pressure(s, 1050, &a);
	CHECK(a == (FC_PLAY_DEEP | FC_FIRE));
}

static void test_no_deep_without_button(void)
{
	unsigned a;
	struct fc_state s = fc_init(CFG);
	s = fc_on_pressure(s, 5000, &a);
	CHECK(a == FC_NONE);
}

static void test_button_down_already_deep(void)
{
	unsigned a;
	struct fc_state s = fc_init(CFG);
	s = fc_on_pressure(s, 2000, &a);
	s = fc_on_button(s, true, &a);
	CHECK(a == (FC_PLAY_PRESS | FC_PLAY_DEEP | FC_FIRE));
}

static void test_release_rearms_and_dup_ignored(void)
{
	unsigned a;
	struct fc_state s = fc_init(CFG);
	s = fc_on_button(s, true, &a);
	s = fc_on_button(s, true, &a);
	CHECK(a == FC_NONE);
	s = fc_on_pressure(s, 1500, &a);
	s = fc_on_button(s, false, &a);
	CHECK(!s.deep_fired);
	s = fc_on_button(s, true, &a);
	CHECK(a == (FC_PLAY_PRESS | FC_PLAY_DEEP | FC_FIRE));
}

static void test_hysteresis_larger_than_threshold_does_not_rearm(void)
{
	unsigned a;
	const struct fc_config cfg = { .deep_threshold = 100, .hysteresis = 200 };
	struct fc_state s = fc_init(cfg);
	s = fc_on_button(s, true, &a);
	s = fc_on_pressure(s, 100, &a);
	CHECK(a == (FC_PLAY_DEEP | FC_FIRE));
	s = fc_on_pressure(s, 0, &a); /* resting pad: must stay armed */
	CHECK(a == FC_NONE);
	CHECK(s.deep_fired);
	s = fc_on_pressure(s, -1, &a);
	CHECK(a == FC_NONE);
}

int main(void)
{
	test_normal_click();
	test_deep_press_fires_once();
	test_rearm_after_hysteresis();
	test_no_deep_without_button();
	test_button_down_already_deep();
	test_release_rearms_and_dup_ignored();
	test_hysteresis_larger_than_threshold_does_not_rearm();
	if (failures) {
		fprintf(stderr, "%d failure(s)\n", failures);
		return EXIT_FAILURE;
	}
	printf("all tests passed\n");
	return EXIT_SUCCESS;
}
