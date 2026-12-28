#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include <Adafruit_MAX31855.h>
#include <DHT.h>
#include "config.h"
#include "secrets.h"
WebServer server(80);
Preferences prefs;
Adafruit_MAX31855 thermo(THERMO_CLK, THERMO_CS, THERMO_DO);
DHT dht(DHT_PIN,DHT11);
float stove=NAN, room=NAN, humidity=NAN, rate=NAN;
float warning=300, critical=250;
uint32_t delaySec=300, lastRead=0, lowSince=0, lastHistory=0;
bool enabled=true, armed=false, low=false, ack=false, buzzer=false, connected=false;
int brightness=100;
const char* status="STARTING";
struct Sample {uint32_t t; float stove,room;};
Sample history[720]; unsigned head=0,count=0;
uint32_t testUntil=0; bool testing=false;
void save(){prefs.putFloat("warning",warning);prefs.putFloat("critical",critical);prefs.putUInt("delay",delaySec);prefs.putBool("enabled",enabled);prefs.putBool("buzzer",buzzer);prefs.putInt("brightness",brightness);}
void number(JsonObject obj,const char* key,float v){if(isfinite(v))obj[key]=v;else obj[key]=nullptr;}
void sendJson(JsonDocument& d){String s;serializeJson(d,s);server.sendHeader("Cache-Control","no-store");server.send(200,"application/json",s);}
void evaluate(uint32_t now){
 if(!isfinite(stove)){status="ERROR";low=false;ack=false;return;}
 if(!enabled){status="PAUSED";low=false;armed=false;ack=false;return;}
 if(stove>=warning+10){armed=true;ack=false;}
 if(!armed){status="IDLE";return;}
 if(stove<critical){if(!low){low=true;lowSince=now;} if(now-lowSince>=delaySec*1000UL){status=ack?"ACKNOWLEDGED":"CRITICAL";return;}}
 else {low=false;ack=false;}
 status=stove<warning?"WARNING":"NORMAL";
}
void readSensors(uint32_t now){
 if(SIMULATION_MODE){if(!isfinite(stove)||stove<150)stove=450;else stove-=1;room=72;humidity=40;}
 else {stove=thermo.readFahrenheit();room=dht.readTemperature(true);humidity=dht.readHumidity();}
 if(!isfinite(stove))rate=NAN;
 if(!count||now-lastHistory>=60000UL){
  if(count){Sample &p=history[(head+719)%720];float minutes=(now-p.t)/60000.0f;rate=minutes>0&&isfinite(p.stove)&&isfinite(stove)?(stove-p.stove)/minutes:NAN;}
  history[head]={now,stove,room};head=(head+1)%720;if(count<720)count++;lastHistory=now;
 }
}
void outputs(uint32_t now){
 bool blink=(now/400)%2; String s=status; bool g=s=="NORMAL", y=s=="WARNING"||(s=="ERROR"&&blink), r=s=="ACKNOWLEDGED"||(blink&&(s=="CRITICAL"||s=="ERROR"));
 if(testing && (int32_t)(now-testUntil)>=0)testing=false;
 if(testing)g=y=r=true;
 // Software PWM, no dependency on ESP32 core-specific LEDC API.
 bool pwm=(now%20)<(unsigned)(brightness/5);
 digitalWrite(LED_GREEN,g&&pwm);digitalWrite(LED_YELLOW,y&&pwm);digitalWrite(LED_RED,r&&pwm);
 digitalWrite(BUZZER_PIN,buzzer&&s=="CRITICAL"&&blink);
}
void settings(JsonObject o){o["warning"]=warning;o["critical"]=critical;o["delay"]=delaySec;o["enabled"]=enabled;o["buzzer"]=buzzer;o["brightness"]=brightness;}
void state(){JsonDocument d;JsonObject o=d.to<JsonObject>();number(o,"stove",stove);number(o,"room",room);number(o,"humidity",humidity);number(o,"rate",rate);number(o,"eta",isfinite(rate)&&rate<0&&stove>critical?(stove-critical)/-rate:NAN);o["status"]=status;o["simulation"]=SIMULATION_MODE;o["rssi"]=WiFi.RSSI();o["uptime"]=millis()/1000;o["ip"]=WiFi.localIP().toString();settings(o);sendJson(d);}
void setup(){Serial.begin(115200);for(int p:{LED_GREEN,LED_YELLOW,LED_RED,BUZZER_PIN}){pinMode(p,OUTPUT);digitalWrite(p,LOW);}prefs.begin("stove",false);warning=prefs.getFloat("warning",300);critical=prefs.getFloat("critical",250);delaySec=prefs.getUInt("delay",300);enabled=prefs.getBool("enabled",true);buzzer=prefs.getBool("buzzer",false);brightness=prefs.getInt("brightness",100);if(!SIMULATION_MODE){thermo.begin();dht.begin();}LittleFS.begin(false);
 WiFi.mode(WIFI_STA);WiFi.setAutoReconnect(true);WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
 server.on("/api/status",HTTP_GET,state);server.on("/api/temperature",HTTP_GET,state);
 server.on("/api/settings",HTTP_GET,[]{JsonDocument d;settings(d.to<JsonObject>());sendJson(d);});
 server.on("/api/settings",HTTP_POST,[]{JsonDocument d;if(deserializeJson(d,server.arg("plain"))||!d["warning"].is<float>()||!d["critical"].is<float>()||!d["delay"].is<int>()||!d["brightness"].is<int>()||!d["enabled"].is<bool>()||!d["buzzer"].is<bool>()){server.send(400,"text/plain","Invalid settings");return;}float w=d["warning"],c=d["critical"];int t=d["delay"],b=d["brightness"];if(!(c>=50&&w>c&&w<=1000&&t>=0&&t<=3600&&b>=5&&b<=100)){server.send(400,"text/plain","Invalid range");return;}warning=w;critical=c;delaySec=t;brightness=b;enabled=d["enabled"];buzzer=d["buzzer"];low=false;ack=false;save();evaluate(millis());state();});
 server.on("/api/history",HTTP_GET,[]{server.setContentLength(CONTENT_LENGTH_UNKNOWN);server.send(200,"application/json","");server.sendContent("[");for(unsigned i=0;i<count;i++){Sample &s=history[(head+720-count+i)%720];JsonDocument d;JsonObject o=d.to<JsonObject>();o["age"]=(millis()-s.t)/1000;number(o,"stove",s.stove);number(o,"room",s.room);String out;serializeJson(d,out);if(i)server.sendContent(",");server.sendContent(out);}server.sendContent("]");server.sendContent("");});
 server.on("/api/acknowledge",HTTP_POST,[]{if(String(status)=="CRITICAL")ack=true;evaluate(millis());state();});
 server.on("/api/test-led",HTTP_POST,[]{testing=true;testUntil=millis()+3000;state();});
 server.on("/api/pause",HTTP_POST,[]{enabled=false;save();evaluate(millis());state();});server.on("/api/resume",HTTP_POST,[]{enabled=true;save();evaluate(millis());state();});
 server.on("/",HTTP_GET,[]{File f=LittleFS.open("/index.html","r");if(!f){server.send(503,"text/plain","Upload LittleFS image first");return;}server.streamFile(f,"text/html");f.close();});server.serveStatic("/style.css",LittleFS,"/style.css");server.serveStatic("/script.js",LittleFS,"/script.js");server.begin();}
void loop(){uint32_t now=millis();bool online=WiFi.status()==WL_CONNECTED;if(online&&!connected){Serial.println(WiFi.localIP());MDNS.begin(HOSTNAME);}if(!online&&connected)MDNS.end();connected=online;if(now-lastRead>=SENSOR_INTERVAL){lastRead=now;readSensors(now);}evaluate(now);outputs(now);if(online)server.handleClient();delay(1);}
