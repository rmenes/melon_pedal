// LVGL settings of the simulator; the board's are in ../firmware/sdkconfig.defaults
#ifndef LV_CONF_H
#define LV_CONF_H
#define LV_COLOR_DEPTH 16
#define LV_USE_STDLIB_MALLOC LV_STDLIB_CLIB
#define LV_USE_STDLIB_STRING LV_STDLIB_CLIB
#define LV_USE_STDLIB_SPRINTF LV_STDLIB_CLIB
#define LV_USE_OS LV_OS_NONE
#define LV_DEF_REFR_PERIOD 20
#define LV_FONT_MONTSERRAT_14 1
#define LV_USE_FONT_PLACEHOLDER 0
#define LV_USE_ASSERT_MALLOC 1
#endif
