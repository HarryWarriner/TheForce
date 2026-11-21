
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

typedef struct
{
  char command;
} Message;

volatile char currentCommand = 'x';
volatile unsigned long lastReceived = 0;

const unsigned long TIMEOUT = 300;

void onReceive(const esp_now_recv_info_t *info,
               const uint8_t *data, int len)
{
  if (len != sizeof(Message))
    return;

  Message incoming;
  memcpy(&incoming, data, sizeof(incoming));

  currentCommand = incoming.command;
  lastReceived = millis();
}

void setup()
{
  Serial.begin(115200);

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();

  esp_wifi_set_channel(1, WIFI_SECOND_CHAN_NONE);

  if (esp_now_init() != ESP_OK)
  {
    Serial.println("ESP-NOW failed");
    return;
  }

  esp_now_register_recv_cb(onReceive);

  Serial.println("Robot ready!");
}

void loop()
{
  char command = currentCommand;

  if (millis() - lastReceived > TIMEOUT)
  {
    command = 'x';
  }

  static char previousCommand = '\0';

  if (command != previousCommand)
  {
    previousCommand = command;

    switch (command)
    {
    case 'w':
      Serial.println("FORWARD");
      break;
    case 's':
      Serial.println("BACKWARD");
      break;
    case 'a':
      Serial.println("LEFT");
      break;
    case 'd':
      Serial.println("RIGHT");
      break;
    case 'q':
      Serial.println("FORWARD LEFT");
      break;
    case 'e':
      Serial.println("FORWARD RIGHT");
      break;
    case 'z':
      Serial.println("BACKWARD LEFT");
      break;
    case 'c':
      Serial.println("BACKWARD RIGHT");
      break;
    case 'x':
      Serial.println("STOP");
      break;
    }
  }

  delay(5);
}
