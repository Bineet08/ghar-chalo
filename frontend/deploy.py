"""Run with boto3 after SAM deploy. Only public static assets are packaged."""
import io
import time
import urllib.request
import zipfile
from pathlib import Path

import boto3

session = boto3.Session(region_name="ap-south-1")
stack = session.client("cloudformation").describe_stacks(StackName="ghar-chalo")["Stacks"][0]
outputs = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
client = session.client("amplify")
branch = dict(appId=outputs["HostingId"], branchName="main")
root = Path(__file__).parent
bundle = io.BytesIO()
with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
    for name in ("index.html", "style.css", "ride.svg", "app.js", "seed_requests.json"):
        content = (root / name).read_text()
        archive.writestr(name, content.replace("API_URL", outputs["ApiUrl"]))
deployment = client.create_deployment(**branch)
upload = urllib.request.Request(deployment["zipUploadUrl"], data=bundle.getvalue(),
                                method="PUT", headers={"Content-Type": "application/zip"})
with urllib.request.urlopen(upload, timeout=60) as response:
    print("Upload", response.status)
job = dict(**branch, jobId=deployment["jobId"])
client.start_deployment(**job)
while True:
    status = client.get_job(**job)["job"]["summary"]["status"]
    print("Amplify", status, flush=True)
    if status == "SUCCEED":
        print(outputs["SiteUrl"])
        break
    if status in ("FAILED", "CANCELLED"):
        raise SystemExit(1)
    time.sleep(5)
