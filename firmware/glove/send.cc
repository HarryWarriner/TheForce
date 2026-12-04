
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

typedef struct {
  char command;
} Message;

Message outgoing;

uint8_t robotAddress[] = {
  0xFF, 0xFF, 0xFF,
  0xFF, 0xFF, 0xFF
};

void setup() {
  Serial.begin(115200);
  delay(1500);

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();

  esp_wifi_set_channel(1, WIFI_SECOND_CHAN_NONE);

  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW failed");
    return;
  }

  esp_now_peer_info_t peerInfo = {};
  memcpy(peerInfo.peer_addr, robotAddress, 6);
  peerInfo.channel = 1;
  peerInfo.encrypt = false;

  if (esp_now_add_peer(&peerInfo) != ESP_OK) {
    Serial.println("Peer failed");
    return;
  }

  Serial.println("Controller ready!");
}

void loop() {
  while (Serial.available()) {
    char command = Serial.read();

    
    if (command == 'w' || command == 'a' ||
        command == 's' || command == 'd' ||
        command == 'q' || command == 'e' ||
        command == 'z' || command == 'c' ||
        command == 'j' || command == 'l' ||
        command == 'x') {

      outgoing.command = command;

      esp_now_send(
        robotAddress,
        (uint8_t*)&outgoing,
        sizeof(outgoing)
      );
    }

  }
}
