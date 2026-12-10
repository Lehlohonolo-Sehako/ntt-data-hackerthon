import json
import os
import sys
import time

import boto3

R = "eu-west-2"
I = "64bf514f-5230-4d1a-b394-013d1b81c407"
FLOW = os.environ.get("FLOW_ID", "311ce6cb-4f9b-4c88-893e-d940670af0f9")
c = boto3.client("connect", region_name=R)
p = boto3.client("connectparticipant", region_name=R)

start = c.start_chat_contact(InstanceId=I, ContactFlowId=FLOW,
                             ParticipantDetails={"DisplayName": "Tester"},
                             SupportedMessagingContentTypes=["text/plain"])
print("contact", start["ContactId"])
conn = p.create_participant_connection(Type=["CONNECTION_CREDENTIALS"],
                                       ParticipantToken=start["ParticipantToken"])
tok = conn["ConnectionCredentials"]["ConnectionToken"]
p.send_event(ConnectionToken=tok, ContentType="application/vnd.amazonaws.connect.event.connection.acknowledged")
seen = set()


def drain(wait):
    end = time.time() + wait
    while time.time() < end:
        t = p.get_transcript(ConnectionToken=tok, SortOrder="ASCENDING", MaxResults=100)
        for m in t["Transcript"]:
            if m["Id"] in seen:
                continue
            seen.add(m["Id"])
            if m.get("Content"):
                print(f"[{m.get('ParticipantRole')}] {m['Content']}")
            elif m.get("ContentType", "").endswith("participant.left") or "ended" in m.get("ContentType", ""):
                print(f"<{m['ContentType']}>")
        time.sleep(2)


drain(12)
for msg in sys.argv[1:]:
    print(f"[ME] {msg}")
    p.send_message(ConnectionToken=tok, ContentType="text/plain", Content=msg)
    drain(25)
try:
    p.disconnect_participant(ConnectionToken=tok)
except Exception:
    pass
