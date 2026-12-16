/**
  ******************************************************************************
  * @file    motor.c
  * @brief   Motor control and obstacle detection (INA226)
  ******************************************************************************
  */

#include "motor.h"
#include "endstop.h"
#include "ina226.h"
#include "power.h"
#include "timebase.h"
#include "tim.h"

#define MOTOR_PWM_TIMER          (&htim17)
#define MOTOR_PWM_CHANNEL        TIM_CHANNEL_1
#define MOTOR_PWM_MAX            49U
#define MOTOR_PWM_FREQ_HZ        20000UL

#define MOTOR_TRAVEL_TIMEOUT_MS  25000U
#define MOTOR_START_IGNORE_MS    250U
#define MOTOR_OVERCURRENT_MS     150U
#define MOTOR_REVERSE_PAUSE_MS   250U
#define MOTOR_SAMPLE_MS          40U
#define MOTOR_READ_ATTEMPTS      3U
#define MOTOR_TICK_STALL_MAX     20000UL
#define MOTOR_HIT_MS             2U

#define MOTOR_SLACK_LEARN_MS     500U
#define MOTOR_SLACK_MS           150U
#define MOTOR_SLACK_RISE_A       0.02f
#define MOTOR_SLACK_RISE_REL     0.25f
#define MOTOR_LEAVE_MS           2000U
#define MOTOR_REWIND_PCT         90U

#define MOTOR_V_NOMINAL_V        6.0f
#define MOTOR_V_MARGIN_V         0.4f
#define MOTOR_I_LIMIT_A          0.45f
#define MOTOR_BRIDGE_R_OHM       1.1f

typedef enum {
  MOTOR_STROKE_REACHED = 0,
  MOTOR_STROKE_TIMEOUT,
  MOTOR_STROKE_OVERCURRENT,
  MOTOR_STROKE_SLACK,
  MOTOR_STROKE_HELD,
  MOTOR_STROKE_CLOCK,
  MOTOR_STROKE_SENSOR
} Motor_Stroke_t;

static Endstop_Pos_t Motor_PosFor(Motor_Dir_t dir)
{
  return (dir == MOTOR_DIR_UP) ? ENDSTOP_POS_TOP : ENDSTOP_POS_BOTTOM;
}

static Motor_Dir_t Motor_Opposite(Motor_Dir_t dir)
{
  return (dir == MOTOR_DIR_UP) ? MOTOR_DIR_DOWN : MOTOR_DIR_UP;
}

static void Motor_SetPins(uint32_t mode)
{
  GPIO_InitTypeDef gpio = {0};

  __HAL_RCC_GPIOB_CLK_ENABLE();

  gpio.Mode  = mode;
  gpio.Pull  = GPIO_NOPULL;
  gpio.Speed = GPIO_SPEED_FREQ_LOW;

  gpio.Pin = PH_Pin;
  HAL_GPIO_Init(PH_GPIO_Port, &gpio);
  gpio.Pin = NSLEEP_Pin;
  HAL_GPIO_Init(NSLEEP_GPIO_Port, &gpio);
}

static void Motor_Duty(uint16_t duty)
{
  __HAL_TIM_SET_COMPARE(MOTOR_PWM_TIMER, MOTOR_PWM_CHANNEL, duty);
}

static void Motor_Begin(void)
{
  uint32_t div = (MOTOR_PWM_MAX + 1U) * MOTOR_PWM_FREQ_HZ;
  uint32_t psc = (HAL_RCC_GetPCLK2Freq() + (div / 2U)) / div;

  MX_TIM17_Init();

  __HAL_TIM_SET_PRESCALER(MOTOR_PWM_TIMER, (psc != 0U) ? (psc - 1U) : 0U);
  __HAL_TIM_SET_AUTORELOAD(MOTOR_PWM_TIMER, MOTOR_PWM_MAX);
  MOTOR_PWM_TIMER->Instance->EGR = TIM_EGR_UG;
  Motor_Duty(0U);

  HAL_GPIO_WritePin(PH_GPIO_Port, PH_Pin, GPIO_PIN_RESET);
  HAL_GPIO_WritePin(NSLEEP_GPIO_Port, NSLEEP_Pin, GPIO_PIN_RESET);
  Motor_SetPins(GPIO_MODE_OUTPUT_PP);
  HAL_GPIO_WritePin(NSLEEP_GPIO_Port, NSLEEP_Pin, GPIO_PIN_SET);

  (void)HAL_TIM_PWM_Start(MOTOR_PWM_TIMER, MOTOR_PWM_CHANNEL);
}

static void Motor_End(void)
{
  Motor_Duty(0U);
  (void)HAL_TIM_PWM_Stop(MOTOR_PWM_TIMER, MOTOR_PWM_CHANNEL);
  (void)HAL_TIM_Base_DeInit(MOTOR_PWM_TIMER);
  HAL_GPIO_DeInit(EN_GPIO_Port, EN_Pin);

  HAL_GPIO_WritePin(NSLEEP_GPIO_Port, NSLEEP_Pin, GPIO_PIN_RESET);
  Motor_SetPins(GPIO_MODE_ANALOG);
}

static void Motor_Drive(Motor_Dir_t dir, uint16_t duty)
{
  HAL_GPIO_WritePin(PH_GPIO_Port, PH_Pin,
                    (dir == MOTOR_DIR_UP) ? GPIO_PIN_SET : GPIO_PIN_RESET);
  Motor_Duty(duty);
}

static float Motor_Regulate(float v_bat, float i_bat, uint16_t *duty, float *i_limit)
{
  float ratio = (MOTOR_V_NOMINAL_V + i_bat * MOTOR_BRIDGE_R_OHM + MOTOR_V_MARGIN_V) / v_bat;

  if (ratio > 1.0f)
    ratio = 1.0f;

  *duty    = (uint16_t)(ratio * (float)(MOTOR_PWM_MAX + 1U) + 0.5f);
  *i_limit = MOTOR_I_LIMIT_A * ratio;

  return ratio;
}

static uint8_t Motor_AtTarget(Motor_Dir_t dir)
{
  return (dir == MOTOR_DIR_UP) ? Endstop_AtTop() : Endstop_AtBottom();
}

static uint8_t Motor_AtStart(Motor_Dir_t dir)
{
  return Motor_AtTarget(Motor_Opposite(dir));
}

static uint8_t Motor_Sense(float *v, float *i)
{
  return (uint8_t)((INA226_Read(v, i) == HAL_OK) && INA226_VoltagePlausible(*v));
}

static Motor_Stroke_t Motor_Stroke(Motor_Dir_t dir, uint32_t hold_ms, uint32_t limit_ms,
                                   uint32_t *run_ms)
{
  uint32_t t_start, t_sample, t_last, t_hit, t_over = 0U, t_slack = 0U, stall = 0U;
  uint32_t elapsed = 0U;
  uint8_t  over = 0U, slack = 0U, fails = 0U, left = 0U, learned = 0U;
  uint8_t  watch = (uint8_t)(dir == MOTOR_DIR_DOWN);
  uint16_t duty, n_base = 0U;
  float    v = 0.0f, i = 0.0f, i_limit, ratio, i_motor, i_base = 0.0f, rise;
  Motor_Stroke_t result;

  do {
    HAL_Delay(MOTOR_SAMPLE_MS);
  } while (!Motor_Sense(&v, &i) && (++fails < MOTOR_READ_ATTEMPTS));

  if (fails >= MOTOR_READ_ATTEMPTS) {
    *run_ms = 0U;
    return MOTOR_STROKE_SENSOR;
  }
  fails = 0U;

  (void)Motor_Regulate(v, i, &duty, &i_limit);
  Motor_Drive(dir, duty);

  t_start  = HAL_GetTick();
  t_sample = t_start;
  t_last   = t_start;
  t_hit    = t_start;

  while (1) {
    uint32_t now = HAL_GetTick();

    elapsed = TICKS_TO_MS(now - t_start);

    if (now != t_last) {
      t_last = now;
      stall  = 0U;
    } else if (++stall >= MOTOR_TICK_STALL_MAX) {
      result = MOTOR_STROKE_CLOCK;
      break;
    }

    if (!Motor_AtTarget(dir) || (elapsed < hold_ms)) {
      t_hit = now;
    } else if (TICKS_TO_MS(now - t_hit) >= MOTOR_HIT_MS) {
      result = MOTOR_STROKE_REACHED;
      break;
    }

    if (elapsed >= limit_ms) {
      result = MOTOR_STROKE_TIMEOUT;
      break;
    }

    if (watch && !left) {
      if (!Motor_AtStart(dir)) {
        left = 1U;
      } else if (elapsed >= MOTOR_LEAVE_MS) {
        result = MOTOR_STROKE_HELD;
        break;
      }
    }

    if (TICKS_TO_MS(now - t_sample) < MOTOR_SAMPLE_MS)
      continue;

    t_sample = now;

    if (!Motor_Sense(&v, &i)) {
      if (++fails >= MOTOR_READ_ATTEMPTS) {
        result = MOTOR_STROKE_SENSOR;
        break;
      }
      continue;
    }
    fails = 0U;

    ratio = Motor_Regulate(v, i, &duty, &i_limit);
    Motor_Drive(dir, duty);

    if (elapsed < MOTOR_START_IGNORE_MS) {
      over  = 0U;
      slack = 0U;
      continue;
    }

    if (i <= i_limit) {
      over = 0U;
    } else if (!over) {
      over   = 1U;
      t_over = now - MS_TO_TICKS(MOTOR_SAMPLE_MS);
    } else if (TICKS_TO_MS(now - t_over) >= MOTOR_OVERCURRENT_MS) {
      result = MOTOR_STROKE_OVERCURRENT;
      break;
    }

    if (!watch)
      continue;

    i_motor = i / ratio;

    if (!learned) {
      i_base += i_motor;
      n_base++;
      if (elapsed >= (MOTOR_START_IGNORE_MS + MOTOR_SLACK_LEARN_MS)) {
        i_base /= (float)n_base;
        learned = 1U;
      }
      continue;
    }

    rise = MOTOR_SLACK_RISE_REL * ((i_base > 0.0f) ? i_base : 0.0f);
    if (rise < MOTOR_SLACK_RISE_A)
      rise = MOTOR_SLACK_RISE_A;

    if (i_motor <= (i_base + rise)) {
      slack = 0U;
    } else if (!slack) {
      slack   = 1U;
      t_slack = now - MS_TO_TICKS(MOTOR_SAMPLE_MS);
    } else if (TICKS_TO_MS(now - t_slack) >= MOTOR_SLACK_MS) {
      result = MOTOR_STROKE_SLACK;
      break;
    }
  }

  *run_ms = elapsed;
  return result;
}

static Motor_Result_t Motor_Finish(Motor_Result_t result, Endstop_Pos_t expected)
{
  Motor_End();

  if (Endstop_Sample() == ENDSTOP_POS_UNKNOWN)
    Endstop_Restore(expected);

  INA226_PowerDown();
  Power_SwitchToRunHSE48MHz();

  return result;
}

void Motor_Init(void)
{
  Motor_End();
}

Motor_Result_t Motor_Move(Motor_Dir_t dir)
{
  Endstop_Pos_t  start  = Endstop_Sample();
  Endstop_Pos_t  target = Motor_PosFor(dir);
  Motor_Dir_t    back   = Motor_Opposite(dir);
  Motor_Stroke_t stroke;
  uint32_t       run_ms = 0U;

  if (start == target)
    return MOTOR_ALREADY;

  if (start == ENDSTOP_POS_UNKNOWN)
    return MOTOR_NO_REFERENCE;

  Power_SwitchToLPRunMSI2MHz();
  Endstop_Acquire();
  Motor_Begin();

  if ((INA226_PowerUp() != HAL_OK) || (INA226_ConfigFast() != HAL_OK))
    return Motor_Finish(MOTOR_SENSOR_ERROR, start);

  stroke = Motor_Stroke(dir, 0U, MOTOR_TRAVEL_TIMEOUT_MS, &run_ms);

  if (stroke == MOTOR_STROKE_REACHED) return Motor_Finish(MOTOR_OK, target);
  if (stroke == MOTOR_STROKE_SENSOR)  return Motor_Finish(MOTOR_SENSOR_ERROR, ENDSTOP_POS_UNKNOWN);
  if (stroke == MOTOR_STROKE_CLOCK)   return Motor_Finish(MOTOR_TIMEOUT, ENDSTOP_POS_UNKNOWN);

  Motor_Duty(0U);
  HAL_Delay(MOTOR_REVERSE_PAUSE_MS);

  if (Motor_AtTarget(dir))
    return Motor_Finish(MOTOR_OK, target);

  if ((stroke == MOTOR_STROKE_HELD) ||
      ((stroke == MOTOR_STROKE_SLACK) && Motor_AtTarget(back))) {
    (void)Motor_Stroke(back, (run_ms / 100U) * MOTOR_REWIND_PCT,
                       MOTOR_TRAVEL_TIMEOUT_MS, &run_ms);
    return Motor_Finish(MOTOR_STUCK, ENDSTOP_POS_UNKNOWN);
  }

  if (stroke == MOTOR_STROKE_TIMEOUT) return Motor_Finish(MOTOR_TIMEOUT, ENDSTOP_POS_UNKNOWN);
  if (stroke != MOTOR_STROKE_SLACK)   return Motor_Finish(MOTOR_STUCK, ENDSTOP_POS_UNKNOWN);

  stroke = Motor_Stroke(back, 0U, MOTOR_TRAVEL_TIMEOUT_MS + run_ms, &run_ms);

  if (stroke == MOTOR_STROKE_REACHED) return Motor_Finish(MOTOR_OBSTACLE, start);
  if (stroke == MOTOR_STROKE_SENSOR)  return Motor_Finish(MOTOR_SENSOR_ERROR, ENDSTOP_POS_UNKNOWN);

  return Motor_Finish(MOTOR_STUCK, ENDSTOP_POS_UNKNOWN);
}
