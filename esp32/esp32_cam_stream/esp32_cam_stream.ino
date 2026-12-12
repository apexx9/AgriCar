/*
 * ESP32-CAM low-latency MJPEG camera for the crop-inspection robot.
 *
 * Role in the system:
 *   ESP32-CAM  --(HTTP MJPEG, port 81 /stream)-->  Raspberry Pi
 *   The Pi pulls frames, runs the pest/disease model, draws the overlay and
 *   re-serves the video to the phone app. The ESP32 does nothing but capture.
 *
 * Endpoints (port 81):
 *   GET /stream   multipart/x-mixed-replace MJPEG stream
 *   GET /capture  one JPEG frame
 *   GET /status   JSON: framesize, quality, fps, rssi, uptime
 *   GET /control?framesize=<0-13>&quality=<4-63>   change settings live
 *
 * Board: "AI Thinker ESP32-CAM" (Tools > Board), PSRAM enabled.
 * Copy secrets.example.h to secrets.h and fill in your Wi-Fi details.
 */

#include "esp_camera.h"
#include "esp_http_server.h"
#include "esp_timer.h"
#include <WiFi.h>

#include "camera_pins.h"
#include "secrets.h"  // WIFI_SSID, WIFI_PASSWORD (+ optional static IP)

// ---- Tunables -------------------------------------------------------------
// VGA (640x480) is a good balance between ML accuracy and latency.
// FRAMESIZE_QVGA (320x240) roughly doubles fps if you need lower latency.
static const framesize_t DEFAULT_FRAMESIZE = FRAMESIZE_VGA;
static const int DEFAULT_JPEG_QUALITY = 12;  // 4 = best, 63 = worst
static const int STREAM_PORT = 81;
#define FLASH_LED_PIN 4

// ---- Stream plumbing ------------------------------------------------------
#define PART_BOUNDARY "frame"
static const char *STREAM_CONTENT_TYPE =
    "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char *STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char *STREAM_PART =
    "Content-Type: image/jpeg\r\nContent-Length: %u\r\nX-Timestamp: %lld\r\n\r\n";

static httpd_handle_t stream_httpd = NULL;
static volatile float current_fps = 0.0f;

static bool init_camera() {
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;  // sensor encodes JPEG in hardware
  config.frame_size = DEFAULT_FRAMESIZE;
  config.jpeg_quality = DEFAULT_JPEG_QUALITY;

  if (psramFound()) {
    config.fb_location = CAMERA_FB_IN_PSRAM;
    config.fb_count = 2;
    // Always hand out the newest frame: old frames are dropped instead of
    // queued, which is what keeps end-to-end latency low.
    config.grab_mode = CAMERA_GRAB_LATEST;
  } else {
    config.fb_location = CAMERA_FB_IN_DRAM;
    config.fb_count = 1;
    config.frame_size = FRAMESIZE_QVGA;
    config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed: 0x%x\n", err);
    return false;
  }

  sensor_t *s = esp_camera_sensor_get();
  // Uncomment if the image is upside down / mirrored on your mount.
  // s->set_vflip(s, 1);
  // s->set_hmirror(s, 1);
  s->set_whitebal(s, 1);
  s->set_exposure_ctrl(s, 1);
  return true;
}

static esp_err_t stream_handler(httpd_req_t *req) {
  char part_buf[96];
  esp_err_t res = httpd_resp_set_type(req, STREAM_CONTENT_TYPE);
  if (res != ESP_OK) return res;
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Cache-Control", "no-store");

  int64_t last = esp_timer_get_time();
  uint32_t frames = 0;

  while (true) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) {
      Serial.println("Frame capture failed");
      res = ESP_FAIL;
      break;
    }

    int64_t ts_ms = esp_timer_get_time() / 1000;
    size_t hlen = snprintf(part_buf, sizeof(part_buf), STREAM_PART,
                           (unsigned)fb->len, (long long)ts_ms);

    res = httpd_resp_send_chunk(req, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, part_buf, hlen);
    if (res == ESP_OK)
      res = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
    esp_camera_fb_return(fb);
    if (res != ESP_OK) break;  // client (the Pi) went away

    frames++;
    int64_t now = esp_timer_get_time();
    if (now - last >= 1000000) {
      current_fps = frames * 1000000.0f / (now - last);
      frames = 0;
      last = now;
    }
  }
  return res;
}

static esp_err_t capture_handler(httpd_req_t *req) {
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    httpd_resp_send_500(req);
    return ESP_FAIL;
  }
  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  esp_err_t res = httpd_resp_send(req, (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

static esp_err_t status_handler(httpd_req_t *req) {
  sensor_t *s = esp_camera_sensor_get();
  char json[200];
  snprintf(json, sizeof(json),
           "{\"framesize\":%d,\"quality\":%d,\"fps\":%.1f,\"rssi\":%d,"
           "\"uptime_s\":%lld,\"psram\":%s}",
           s->status.framesize, s->status.quality, current_fps, WiFi.RSSI(),
           (long long)(esp_timer_get_time() / 1000000),
           psramFound() ? "true" : "false");
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, json, strlen(json));
}

static esp_err_t control_handler(httpd_req_t *req) {
  char query[64];
  char value[8];
  sensor_t *s = esp_camera_sensor_get();
  if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
    if (httpd_query_key_value(query, "framesize", value, sizeof(value)) == ESP_OK) {
      int fs = atoi(value);
      if (fs >= 0 && fs <= FRAMESIZE_UXGA) s->set_framesize(s, (framesize_t)fs);
    }
    if (httpd_query_key_value(query, "quality", value, sizeof(value)) == ESP_OK) {
      int q = atoi(value);
      if (q >= 4 && q <= 63) s->set_quality(s, q);
    }
    if (httpd_query_key_value(query, "flash", value, sizeof(value)) == ESP_OK) {
      digitalWrite(FLASH_LED_PIN, atoi(value) ? HIGH : LOW);
    }
  }
  return status_handler(req);
}

static void start_server() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = STREAM_PORT;
  config.ctrl_port = 32769;
  config.max_open_sockets = 4;
  config.stack_size = 8192;

  httpd_uri_t stream_uri = {"/stream", HTTP_GET, stream_handler, NULL};
  httpd_uri_t capture_uri = {"/capture", HTTP_GET, capture_handler, NULL};
  httpd_uri_t status_uri = {"/status", HTTP_GET, status_handler, NULL};
  httpd_uri_t control_uri = {"/control", HTTP_GET, control_handler, NULL};

  if (httpd_start(&stream_httpd, &config) == ESP_OK) {
    httpd_register_uri_handler(stream_httpd, &stream_uri);
    httpd_register_uri_handler(stream_httpd, &capture_uri);
    httpd_register_uri_handler(stream_httpd, &status_uri);
    httpd_register_uri_handler(stream_httpd, &control_uri);
  }
}

static void connect_wifi() {
  WiFi.mode(WIFI_STA);
#ifdef STATIC_IP
  IPAddress ip, gw, mask;
  ip.fromString(STATIC_IP);
  gw.fromString(STATIC_GATEWAY);
  mask.fromString(STATIC_SUBNET);
  WiFi.config(ip, gw, mask);
#endif
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  WiFi.setSleep(false);  // Wi-Fi power save adds 100ms+ of jitter
  Serial.print("Connecting to Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
  }
  Serial.println();
  Serial.printf("Camera ready: http://%s:%d/stream\n",
                WiFi.localIP().toString().c_str(), STREAM_PORT);
}

void setup() {
  Serial.begin(115200);
  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  if (!init_camera()) {
    delay(3000);
    ESP.restart();
  }
  connect_wifi();
  start_server();
}

void loop() {
  // Reconnect if the access point drops us; the Pi's reader reconnects too.
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("Wi-Fi lost, reconnecting...");
    WiFi.reconnect();
    delay(2000);
  }
  delay(1000);
}
