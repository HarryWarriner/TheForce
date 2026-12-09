// ESP32-S3, Arduino ESP32 core 3.x. Diagnostic only: no motor commands.
#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp_system.h>
constexpr int BUTTON = 6, R = 7, G = 8, B = 9;
constexpr bool COMMON_ANODE = true;
constexpr uint32_t MAGIC = 0x46524338, COUNT = 600, PERIOD = 50;
struct Packet
{
    uint32_t magic, run, seq;
};
static_assert(sizeof(Packet) == 12, "Packet size");
uint8_t peer[6] = {255, 255, 255, 255, 255, 255};
bool ok = false, active = false, done = false, previous = HIGH;
uint32_t run = 0, seq = 0, next = 0, lastEdge = 0, errors = 0;
void led(bool r, bool g, bool b)
{
    digitalWrite(R, r ^ COMMON_ANODE);
    digitalWrite(G, g ^ COMMON_ANODE);
    digitalWrite(B, b ^ COMMON_ANODE);
}
void setup()
{
    Serial.begin(115200);
    pinMode(BUTTON, INPUT_PULLUP);
    for (int p : {R, G, B})
        pinMode(p, OUTPUT);
    led(1, 0, 0);
    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    if (esp_wifi_set_channel(1, WIFI_SECOND_CHAN_NONE) != ESP_OK || esp_now_init() != ESP_OK)
        return;
    esp_now_peer_info_t p = {};
    memcpy(p.peer_addr, peer, 6);
    p.channel = 1;
    p.ifidx = WIFI_IF_STA;
    p.encrypt = false;
    ok = esp_now_add_peer(&p) == ESP_OK;
}
void loop()
{
    uint32_t now = millis();
    if (!ok)
    {
        led((now / 250) % 2, 0, 0);
        return;
    }
    bool level = digitalRead(BUTTON);
    if (level != previous && now - lastEdge >= 40)
    {
        previous = level;
        lastEdge = now;
        if (level == LOW && !active)
        {
            run = esp_random();
            seq = 0;
            errors = 0;
            next = now;
            active = true;
            done = false;
        }
    }
    if (active && (int32_t)(now - next) >= 0)
    {
        Packet p = {MAGIC, run, seq};
        if (esp_now_send(peer, (uint8_t *)&p, sizeof(p)) != ESP_OK)
            errors++;
        seq++;
        next = now + PERIOD;
        if (seq == COUNT)
        {
            active = false;
            done = true;
            Serial.printf("END,%lu,%lu\n", (unsigned long)run, (unsigned long)errors);
        }
    }
    if (active)
        led(0, 0, (now / 250) % 2);
    else if (done)
        led(errors > 0, errors == 0, 0);
    else
        led(0, 1, 1);
    delay(1);
}
