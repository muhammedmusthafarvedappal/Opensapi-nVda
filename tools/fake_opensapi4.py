#!/usr/bin/env python3
import sys, json, struct, math
args = sys.argv[1:]
VOICES = [{"name":"Sam","engine":"microsoft","gender":"male","age":30,"speaker":"Sam","style":"","language":"en-US","sampleRate":22050,"pitch":{"default":100,"minimum":50,"maximum":250},"speed":{"default":150,"minimum":50,"maximum":300}},
          {"name":"Adult Male #1, American English (TruVoice)","engine":"truvoice","gender":"male","age":30,"speaker":"Peter","style":"","language":"en-US","sampleRate":11025,"pitch":{"default":90,"minimum":40,"maximum":200},"speed":{"default":170,"minimum":60,"maximum":350}}]
if args[:1] == ["voices"]:
    print(json.dumps(VOICES)); sys.exit(0)
if args[:1] == ["version"]:
    print("opensapi4 test"); sys.exit(0)
out = sys.stdout.buffer
for line in sys.stdin.buffer:
    if not line.strip(): continue
    req = json.loads(line)
    v = next((x for x in VOICES if x["name"] == req.get("voice","Sam")), VOICES[0])
    rate = v["sampleRate"]
    def msg(d): out.write((json.dumps(d)+"\n").encode()); out.flush()
    if not req.get("text"): msg({"id":req["id"],"type":"error","error":"no text"}); continue
    msg({"id":req["id"],"type":"format","sampleRate":rate,"bits":16,"channels":1})
    n = int(rate * 0.04 * len(req["text"]) )
    pcm = b"".join(struct.pack("<h", int(8000*math.sin(i*0.05))) for i in range(n))
    for i in range(0, len(pcm), 8192):
        piece = pcm[i:i+8192]
        msg({"id":req["id"],"type":"audio","bytes":len(piece)}); out.write(piece); out.flush()
    msg({"id":req["id"],"type":"done","samples":n})
