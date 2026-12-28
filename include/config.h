#pragma once

// Development mode
#define SIMULATION_MODE true

// MAX31855
#define THERMO_CLK 18
#define THERMO_CS  5
#define THERMO_DO  19

// DHT11
#define DHT_PIN 32

// Status LEDs
#define LED_GREEN  25
#define LED_YELLOW 26
#define LED_RED    27

// Buzzer
#define BUZZER_PIN 33

// Illustrative temperature thresholds (Fahrenheit)
#define DEFAULT_WARNING_TEMP 300.0
#define DEFAULT_CRITICAL_TEMP 250.0
#define DEFAULT_ALERT_DELAY 300000UL

// Sensor polling interval
#define SENSOR_INTERVAL 2000UL

// Local hostname
#define HOSTNAME "woodstove"