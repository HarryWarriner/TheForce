
// Diagnostic receiver - no motor control

#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>

constexpr uint32_t MAGIC = 0x46524338;

struct Packet
{
  uint32_t magic;
  uint32_t run;
  uint32_t seq;
};

struct Record
{
  Packet p;
  int rssi;
  uint8_t mac[6];
};

QueueHandle_t q = nullptr;

volatile uint32_t drops = 0;
bool ok = false;

uint32_t lastStatus = 0;

// Explicit function declarations
void setup();
void loop();

void receive(
    const esp_now_recv_info_t *info,
    const uint8_t *data,
    int len);

// ESP-NOW receive callback
void receive(
    const esp_now_recv_info_t *info,
    const uint8_t *data,
    int len)
{
  if (!info || !data || len != sizeof(Packet))
  {
    return;
  }

  Record r = {};

  memcpy(&r.p, data, sizeof(Packet));

  if (r.p.magic != MAGIC || r.p.seq >= 600)
  {
    return;
  }

  r.rssi = info->rx_ctrl ? info->rx_ctrl->rssi : 0;

  memcpy(r.mac, info->src_addr, 6);

  if (xQueueSend(q, &r, 0) != pdTRUE)
  {
    drops++;
  }
}

void setup()
{
  Serial.begin(115200);

  q = xQueueCreate(128, sizeof(Record));

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();

  ok = q &&
       esp_wifi_set_channel(
           1, WIFI_SECOND_CHAN_NONE) == ESP_OK &&
       esp_now_init() == ESP_OK &&
       esp_now_register_recv_cb(receive) == ESP_OK;
}

void loop()
{

  // Print receiver status every second
  if (millis() - lastStatus >= 1000)
  {
    lastStatus = millis();

    Serial.printf(
        "%s,%lu\n",
        ok ? "READY" : "INIT_FAILED",
        (unsigned long)drops);
  }

  // Print received packets
  Record r;

  while (ok && xQueueReceive(q, &r, 0) == pdTRUE)
  {

    Serial.printf(
        "RX,%lu,%lu,%d,%02X:%02X:%02X:%02X:%02X:%02X\n",
        (unsigned long)r.p.run,
        (unsigned long)r.p.seq,
        r.rssi,
        r.mac[0],
        r.mac[1],
        r.mac[2],
        r.mac[3],
        r.mac[4],
        r.mac[5]);
  }

  delay(1);
}
