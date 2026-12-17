#include <OneWire.h>
#include <DallasTemperature.h>
#include <Wire.h>

// Project wiring: SHT31 SDA=GPIO21, SCL=GPIO22; DS18B20 DATA=GPIO23.
constexpr int DS18B20_PIN = 23;
constexpr int SHT31_SDA = 21;
constexpr int SHT31_SCL = 22;
constexpr uint8_t SHT31_ADDRESS = 0x44;
// Matches config/research.json and the live acquisition age limits.
constexpr uint32_t SAMPLE_INTERVAL_MS = 10000;

OneWire oneWire(DS18B20_PIN);
DallasTemperature ds18b20(&oneWire);
uint32_t sequenceNumber = 0;
uint32_t lastSampleMs = 0;

bool readSHT31(float &temperature, float &humidity) {
  Wire.beginTransmission(SHT31_ADDRESS);
  Wire.write(0x24);  // High repeatability, no clock stretching
  Wire.write(0x00);
  if (Wire.endTransmission() != 0) return false;

  delay(20);
  if (Wire.requestFrom(SHT31_ADDRESS, (uint8_t)6) != 6) return false;

  uint8_t bytes[6];
  for (uint8_t i = 0; i < 6; ++i) bytes[i] = Wire.read();

  const uint16_t rawTemperature = ((uint16_t)bytes[0] << 8) | bytes[1];
  const uint16_t rawHumidity = ((uint16_t)bytes[3] << 8) | bytes[4];
  temperature = -45.0f + 175.0f * rawTemperature / 65535.0f;
  humidity = 100.0f * rawHumidity / 65535.0f;
  return true;
}

void setup() {
  Serial.begin(115200);
  Wire.begin(SHT31_SDA, SHT31_SCL);
  ds18b20.begin();
  lastSampleMs = millis() - SAMPLE_INTERVAL_MS;  // Send the first sample immediately.
}

void loop() {
  const uint32_t now = millis();
  if ((uint32_t)(now - lastSampleMs) < SAMPLE_INTERVAL_MS) return;
  lastSampleMs = now;
  ++sequenceNumber;  // Increment on every attempted sample.

  float airTemperature = NAN;
  float humidity = NAN;
  const bool shtOk = readSHT31(airTemperature, humidity);

  ds18b20.requestTemperatures();
  const float surfaceTemperature = ds18b20.getTempCByIndex(0);
  const bool probeOk = surfaceTemperature != DEVICE_DISCONNECTED_C;

  // Emit only complete, valid measurements. The host assigns the UTC timestamp.
  if (!shtOk || !probeOk || isnan(airTemperature) || isnan(humidity)) return;

  Serial.printf("M1,%lu,%lu,%.2f,%.2f,%.2f,%lu\n",
                (unsigned long)sequenceNumber,
                (unsigned long)millis(),
                airTemperature,
                humidity,
                surfaceTemperature,
                (unsigned long)ESP.getFreeHeap());
}
