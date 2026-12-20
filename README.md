# Ghar Chalo

Ghar Chalo groups students travelling from campus to a railway station or the airport for winter break. Each cab card shows who rides together, pickup order, departure time and estimated fare per person. When a train is delayed, the app updates the plan and highlights riders who changed cabs.

[Open the live demo](https://main.doixmrz13pj4f.amplifyapp.com/) · [Read the specification](SPEC.md)

> **Use synthetic data.** The shared API allows anyone to read and change requests without signing in. “My requests” uses IDs saved in this browser. Travel times are placeholders, and the app does not book cabs.

## Try a delay

For a repeatable example, start with an empty local session and use the same browser for both requests.

1. Add two riders with different nicknames. Give each one bag and select Gate A → Varanasi Cantt, 03:30–04:15.
2. Select **Solve cab plan**. Both riders should share one cab leaving at 03:55 for ₹215 each. Check for **0 rule violations**.
3. Select **My train is delayed** for one rider, enter 60 minutes and select **Update plan**. The delayed rider moves to Cab 2 at 04:55. The other stays in Cab 1. The new estimate is ₹430 each.

## Architecture

```mermaid
flowchart LR
    A[Amplify Hosting] -->|HTML, CSS, JS| B[Student browser]
    B <-->|HTTPS and JSON| G[API Gateway]
    G <--> L[Python 3.12 Lambda]
    L <-->|Within Lambda| S[Solver and independent checker]
    L <--> R[(DynamoDB Requests)]
    L <--> P[(DynamoDB Plans)]
```

- [Frontend](frontend/) sends requests over HTTP. The browser never needs AWS credentials.
- [Lambda handler](backend/api.py) validates input and supplies the travel-time matrix. [Storage](backend/storage.py) writes request changes and new plans atomically. Requests use `id`. Plans use `event_id` and `version`, with version zero reserved for concurrency control.
- [Solver](solver/planner.py) groups riders by destination and checks pickup permutations. [Replanning](solver/replan.py) tries to keep the current cab, then tries another cab, one swap or a new cab. The [independent checker](solver/checker.py) audits returned plans.
- [Solver settings](solver/config.py) limit each cab to four riders and six bags. Riders need at least 10 minutes of shared availability and at most 20 minutes of detour each. Women-only requests require an all-female group.
- [Sample data](data/places.json) contains 20 example requests. Solver tests adapt them to the request schema. Select **Load sample** to add missing IDs from [the 20 frontend samples](frontend/seed_requests.json) and solve all active requests. Repeating this preserves existing requests, including delays.

## Local setup

Run commands from the repository root in a POSIX shell. Use Python 3.12 with `venv`. The solver uses only the standard library. For local API testing, install the AWS SAM CLI and GNU Make, and start Docker. For deployment, also install the AWS CLI and configure an AWS session.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install pytest boto3
pytest solver -q
pytest backend -q
```

The two storage tests skip unless `DYNAMODB_LOCAL_PORT` is set. To include them, start DynamoDB Local in a separate terminal and leave it running during the test.

```sh
docker run --rm -p 127.0.0.1:8000:8000 amazon/dynamodb-local -jar DynamoDBLocal.jar -inMemory -sharedDb
```

```sh
DYNAMODB_LOCAL_PORT=8000 pytest backend/tests/test_storage.py -q
```

### Run the API

```sh
export AWS_DEFAULT_REGION=ap-south-1
sam build && sam local start-api
```

Open [the local requests endpoint](http://127.0.0.1:3000/requests). A fresh session returns `[]`. SAM uses the warm Lambda container configured in [samconfig.toml](samconfig.toml). Replacing the container clears local data. DynamoDB Local is only used by the storage tests.

To test all six routes, run the following in a second terminal against a fresh SAM session. Restart SAM before trying the browser demo.

```sh
. .venv/bin/activate
SAM_HTTP=1 pytest backend/tests/test_api.py -q
```

### Run the frontend

Keep SAM running. The deployment script normally substitutes the API URL. For local use, serve a temporary copy with the local endpoint so the checked-in files stay unchanged.

```sh
site=$(mktemp -d)
cp frontend/index.html frontend/style.css frontend/ride.svg frontend/seed_requests.json "$site/"
sed 's|API_URL|http://127.0.0.1:3000|' frontend/app.js > "$site/app.js"
python3.12 -m http.server 8080 --bind 127.0.0.1 --directory "$site"
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080) and try the two-rider example above. Stop each server with Ctrl+C.

## Deploy to AWS

The [SAM template](template.yaml) defines the API, Lambda, IAM permissions, two DynamoDB tables, Amplify app and production branch. AWS resources can incur charges. Check the account before deploying, especially when updating an existing stack.

### 1. Deploy the infrastructure and API

Use the **ghar-chalo** stack in **ap-south-1**. The [frontend publisher](frontend/deploy.py) looks up that exact stack and region. Use the default AWS profile or set `AWS_PROFILE` in the shell. Keep credentials out of the repository.

```sh
. .venv/bin/activate
export AWS_DEFAULT_REGION=ap-south-1
aws sts get-caller-identity
sam validate --lint
sam build && sam deploy --guided
```

Enter `ghar-chalo` for the stack and `ap-south-1` for the region. Review the change set, IAM role creation and public API prompts. Save the deployment settings to `samconfig.toml` for repeat deployments. With those settings saved, use `sam build && sam deploy` for later infrastructure or backend updates.

### 2. Publish the frontend

```sh
python frontend/deploy.py
```

The script reads the CloudFormation outputs, inserts `ApiUrl` into the packaged JavaScript and uploads five static assets to Amplify's `main` branch. Wait for `Amplify SUCCEED` and open the printed `SiteUrl`. Run this command again after frontend changes or an API URL change. Git pushes do not trigger publishing.

### 3. Verify the deployment

```sh
aws cloudformation describe-stacks --stack-name ghar-chalo --region ap-south-1 \
  --query 'Stacks[0].Outputs' --output table
```

Check that `SiteUrl`, `ApiUrl` and `HostingId` are present. On a fresh deployment, repeat the two-rider example, reload the site and open **Cab plan**. The updated plan should still be visible. On a shared deployment, existing requests can change the grouping and fares.

## Optional API features

### Bedrock ride drafts

Send `POST /parse` a JSON body such as `{"text":"5 AM train, I can leave between 3:30 and 4:15"}`. The expected response is `{"draft":{"earliest":210,"latest":255},"confirmed":false}`. The times are minutes after midnight. Parsing does not store a request or change a plan.

Review the draft, correct any mistakes and fill in every missing [request field](SPEC.md#4-data-model), including a new unique ID. Submit the completed envelope to `POST /requests` with `confirmed` set to the boolean `true`. The API validates the fields again. The existing manual form still submits ordinary requests directly.

The parser uses the Amazon Nova Micro APAC inference profile from Mumbai. Requests may be processed in other APAC regions. Use synthetic text. The public endpoint can incur model charges.

### SNS cab updates

An operator can subscribe a consenting rider's email to their request ID. Replace the example address and ID before running this command. Use a new ID for every ride and always include the filter.

```sh
topic=$(aws cloudformation describe-stacks --region ap-south-1 --stack-name ghar-chalo \
  --query 'Stacks[0].Outputs[?OutputKey==`UpdatesTopic`].OutputValue | [0]' --output text)
aws sns subscribe --region ap-south-1 --topic-arn "$topic" --protocol email \
  --notification-endpoint rider@example.com \
  --attributes '{"FilterPolicy":"{\"request_id\":[\"example-ride-id\"]}"}'
```

The recipient must confirm the SNS email. After a delay, addition or cancellation changes an existing rider's cab, membership, route, fare or departure, the API publishes an update for that rider after saving the plan. Delivery is best effort. Check `GET /plan` for the latest assignments. Use the unsubscribe link in the email to stop alerts.
