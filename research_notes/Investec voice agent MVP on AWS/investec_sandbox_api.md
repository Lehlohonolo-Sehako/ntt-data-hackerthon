# Investec Open API (Private Banking / Programmable Banking) Sandbox: Verified Developer Facts (Dec 2026)

Method note: alongside reading the docs, the sandbox was called live on 2026-12-10 (~10:22 UTC) from a local macOS machine using the shared sandbox credentials published in the Investec Developer Community repo. Anything marked "[LIVE TEST 2026-12-10]" was observed directly, not just read in documentation. The official API reference pages on developer.investec.com render with JavaScript and could not be read by the fetch tool, so some official per-field definitions were not checked directly.

## 1. Are the base URL, token endpoint, headers, auth flow, TTL and data endpoints correct? Is a scope parameter required?

### Takeaway
The draft spec is correct. The base URL `https://openapisandbox.investec.com` works, and so do `POST /identity/v2/oauth2/token` (client_credentials, Basic auth, `x-api-key`) and the three `/za/pb/v1/...` GET endpoints. The token TTL is `expires_in: 1799` seconds, returned as an integer in the live sandbox. No `scope` parameter is needed: the sandbox grants `accounts balances beneficiarypayments transactions transfers` by default.

### Cited Findings
- The official community auth guide's cURL is: `POST https://openapi.investec.com/identity/v2/oauth2/token` with headers `x-api-key`, `Accept: application/json`, `Content-Type: application/x-www-form-urlencoded`, `Authorization` (Basic), and body `grant_type=client_credentials`. It says to request a new token "once the current one expires after 30 minutes" — [Investec Community Wiki: How to authenticate](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-authenticate)
- That wiki's example response shows `"expires_in": "1799"` as a string, `"scope": "accounts"`, and a key written `"access token"` (with a space, almost certainly a typo for `access_token`) — [Community Wiki: How to authenticate](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-authenticate)
- [LIVE TEST 2026-12-10] `POST https://openapisandbox.investec.com/identity/v2/oauth2/token` with Basic `client_id:client_secret`, an `x-api-key` header and form body `grant_type=client_credentials` returned HTTP 200: `{"access_token":"yzZtPZp1O2E3SiidxGAw3Qz3cXnC","token_type":"Bearer","expires_in":1799,"scope":"accounts balances beneficiarypayments transactions transfers"}`. `expires_in` was an integer here, not a string. Credentials came from [Investec-Developer-Community/investec_open_api README](https://github.com/Investec-Developer-Community/investec_open_api/blob/master/README.md)
- [LIVE TEST 2026-12-10] In the sandbox, the token request also returned 200 without the `x-api-key` header. Still send it, because production docs require it — [Community Wiki: How to authenticate](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-authenticate)
- The developer portal says production tokens are OAuth 2.0 Client Credentials, expire after about 30 minutes, and are sent as `Authorization: Bearer <access_token>`. Scope is not an OAuth parameter there: access is set per API key when you create it, by choosing accounts and permissions — [developer.investec.com/individuals](https://developer.investec.com/individuals)
- The PB endpoints documented in the community quick start are `GET /za/pb/v1/accounts`, `GET /za/pb/v1/accounts/:accountId/balance` and `GET /za/pb/v1/accounts/:accountId/transactions`, with `fromDate`/`toDate` as ISO 8601 dates. Requests need a Bearer token, and the guide says to send `Accept: application/json` — [Community Wiki: How to get your account, balance and transaction data](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-get-your-transaction-history)
- [LIVE TEST 2026-12-10] All three GET endpoints returned 200 on the sandbox host with only `Authorization: Bearer <token>`. Leaving out `Accept` and `x-api-key` still worked. A bogus bearer token returned `401` with an empty body.
- Production host is `https://openapi.investec.com`, with the same paths — [Community Wiki: How to authenticate](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-authenticate)

### Inferences
- Cache the token in the Lambda's global scope and refresh it about 60 seconds before `expires_in`. Parse `expires_in` with `int(...)` so the code works whether it arrives as a string (as in the docs) or an integer (as in the live sandbox).
- Keep sending `x-api-key` on the token call (and `Accept: application/json` on GETs) so the code also works in production.

### Gaps
- The official OpenAPI spec on developer.investec.com (`/api-reference/SA PB Account Information`) renders with JavaScript and could not be read, so its exact wording could not be checked.

## 2. What are the exact JSON response shapes?

### Takeaway
Every response is wrapped as `{"data": {...}, "links": {"self": ...}, "meta": {"totalPages": 1}}`.
- **Accounts:** `data.accounts[]` holds `accountId`, `accountNumber`, `accountName`, `referenceName`, `productName`, `kycCompliant`, `profileId` and `profileName`.
- **Balance:** `data` holds `accountId`, `currentBalance`, `availableBalance`, `budgetBalance`, `straightBalance`, `cashBalance` and `currency`.
- **Transactions:** `data.transactions[]` holds `accountId`, `type` (CREDIT/DEBIT), `transactionType`, `status` (POSTED/PENDING), `description`, `cardNumber`, `postedOrder`, `postingDate`, `valueDate`, `actionDate`, `transactionDate`, `amount` (always positive; read the sign from `type`), `runningBalance` and `uuid`.

### Cited Findings
- [LIVE TEST 2026-12-10] `GET /za/pb/v1/accounts` (first item verbatim; there are 8 accounts across Profiles A/B/C):
  ```json
  {"data":{"accounts":[{"accountId":"3353431574710163189587446","accountNumber":"10011425044","accountName":"Mr Smith","referenceName":"Mr Smith Main","productName":"Private Bank Account","kycCompliant":true,"profileId":"10163189587444","profileName":"Profile A"}, ...]},"links":{"self":"https://openapisandbox.investec.com/za/pb/v1/accounts"},"meta":{"totalPages":1}}
  ```
  Other sandbox accounts include productName values "PrimeSaver", "MoneyFund Tracker", "Cash Management Account" and "Investec Youth Account". The account holders are "Mr Smith", "Mrs Little Smith" and "Mr Little Smith".
- [LIVE TEST 2026-12-10] `GET /za/pb/v1/accounts/3353431574710163189587446/balance`:
  ```json
  {"data":{"accountId":"3353431574710163189587446","currentBalance":33607.16,"availableBalance":33607.16,"budgetBalance":0,"straightBalance":0,"cashBalance":0,"currency":"ZAR"},"links":{"self":"https://openapisandbox.investec.com/za/pb/v1/accounts/3353431574710163189587446/balance"},"meta":{"totalPages":1}}
  ```
  The community wiki example shows the same 33607.16 ZAR values — [Community Wiki: transaction data](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-get-your-transaction-history)
- [LIVE TEST 2026-12-10] `GET /za/pb/v1/accounts/{id}/transactions` item (verbatim):
  ```json
  {"accountId":"3353431574710163189587446","type":"DEBIT","transactionType":"CardPurchases","status":"POSTED","description":"SASOL KURUMAN MANOR KURUMAN MAN ZA","cardNumber":"402261xxxxxx0018","postedOrder":10600,"postingDate":"2026-09-12","valueDate":"2026-09-30","actionDate":"2026-12-10","transactionDate":"2026-09-10","amount":237.29,"runningBalance":9762.71,"uuid":"87446202609120010600"}
  ```
  The `type` values seen were `CREDIT` and `DEBIT`. `transactionType` values included ATMWithdrawals, CardPurchases, DebitOrders, Deposits, FasterPay, FeesAndInterest and OnlineBankingPayments. Dates are `YYYY-MM-DD` strings, and `amount` is a positive number.
- The community wiki lists the same PB transaction fields (`type`, `transactionType`, `status`, `description`, `cardNumber`, `postedOrder`, `postingDate`, `valueDate`, `actionDate`, `transactionDate`, `amount`, `runningBalance`) — [Community Wiki: transaction data](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-get-your-transaction-history)
- Field meanings: `transactionDate` is "the date that you swiped your card or issued a payment", and `postingDate` is "the date that the amount was deducted from your balance". The wiki says to "ignore transactions while their Posted Order =0" — [Community FAQs](https://investec.gitbook.io/programmable-banking-community-wiki/feedback-and-support/community-faqs)
- [LIVE TEST 2026-12-10] Pending transactions come from `GET /za/pb/v1/accounts/{id}/pending-transactions`, or from `?includePending=true` on `/transactions`. Pending items have fewer fields and `postingDate`/`transactionType` set to null, for example: `{"accountId":"3353431574710163189587446","type":"DEBIT","status":"PENDING","description":"Amazon Retail            Lagos        ZA","transactionDate":"2026-12-10","amount":999}`. The Ruby community client also exposes `pending_transactions(account_id, {fromDate:, toDate:})` — [investec_open_api README](https://github.com/Investec-Developer-Community/investec_open_api/blob/master/README.md)
- [LIVE TEST 2026-12-10] Query parameters that work on `/transactions`:
  - `fromDate` and `toDate`, which filter on postingDate, for example `fromDate=2026-12-01&toDate=2026-12-10` returned 28 items.
  - `transactionType=CardPurchases`, which returned only CardPurchases.
  - `includePending=true`, which returned 266 items instead of 263.

  An invalid date returns `400 {"fromDate":["The value 'bad' is not valid."]}`. An invalid accountId returns `400 The specified account is invalid. (Parameter 'accountId')` as plain text, not JSON.
- The wiki says filtering uses the posting date — [Community Wiki: transaction data](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide/how-to-get-your-transaction-history)

### Inferences
- For a voice agent, a signed amount is `amount if type == "CREDIT" else -amount`. To read a pending item aloud, drop the null fields or fall back to `transactionDate`.
- Error bodies are not consistently JSON (the 401 body is empty, and the bad-account 400 is plain text), so wrap `response.json()` in try/except.

### Gaps
- No pagination parameter was found. Every sandbox call returned `meta.totalPages: 1`. The wiki says a pagination parameter exists for longer histories but does not name it.

## 3. How do you get sandbox credentials? Are shared ones published? How long does signup take, and is an SA Investec account needed?

### Takeaway
No signup is needed for the sandbox. Shared sandbox credentials are published in the Investec Developer Community's GitHub repo, and Investec's portal has a "Sandbox" section listing them. These credentials worked on 2026-12-10. Production credentials need an Investec (South African) Private Banking client, created by the main account holder through Investec Online. No turnaround time is published.

### Cited Findings
- Published shared sandbox credentials (Ruby client README, "Running in Sandbox mode"):
  - client_id (redacted; see community README)
  - client_secret (redacted; see community README)
  - api_key (redacted; see community README)
  - base_url `https://openapisandbox.investec.com/`

  Source: [Investec-Developer-Community/investec_open_api README](https://github.com/Investec-Developer-Community/investec_open_api/blob/master/README.md). The README says the repo is community-maintained and not endorsed or supported by Investec.
- [LIVE TEST 2026-12-10] Those exact credentials returned 200 tokens and data from every endpoint tested.
- Investec's developer portal says its Sandbox section provides the client_id, client_secret, x-api-key and auth header format — [developer.investec.com/individuals](https://developer.investec.com/individuals). The fetch tool could not render the credential values on that page.
- Investec's terms describe the sandbox as "a sandbox environment accessible on the Investec Developer Portal bearing mock client data for testing purposes" — [developer.investec.com Terms of Use](https://developer.investec.com/terms-of-use) (via search snippet)
- Production credentials steps:
  1. Log in to Investec Online and go to Manage, then Bank integrations.
  2. Accept the Direct API terms on the Direct API tab.
  3. Select the connection tile to see the Client ID and secret.
  4. Click "Create new API key" and set an alias, the accounts and the permissions.

  "Only the main account holder can access credentials or create API keys." — [developer.investec.com/individuals](https://developer.investec.com/individuals)
- The separate "getting started steps" flow (register on the portal, apply for a product, send Investec a JWKS URL and app name for verification) is for third-party and intermediary apps. It gives no timing — [developer.investec.com getting-started-steps](https://developer.investec.com//getting-started-steps)

### Inferences
- A hackathon team without Investec accounts can build and demo end to end against the sandbox with the shared credentials immediately. Store them in Lambda env vars or Secrets Manager anyway, so the code can switch to production later.
- Production access is self-service and likely immediate for an existing SA Private Banking client, but no timing is documented.

### Gaps
- No official turnaround time and no published eligibility list for non-SA residents were found. The `/za/` paths and the Investec Online flow suggest an SA client account is required for production.
- Nothing found guarantees the shared sandbox credentials won't be rotated. Re-check them before demo day.

## 4. Rate limits, CORS/IP restrictions and sandbox quirks

### Takeaway
No numeric rate limit is published, and none was hit in testing. No IP whitelisting is needed. CORS is permissive in the sandbox. The biggest quirk is that sandbox data is synthetic and rolling: dates are generated relative to "today", and postingDate can be in the future.

### Cited Findings
- On rate limits, Investec only says request counts are "controlled and limited based on the specific use case being implemented" and gives no figures — [developer.investec.com/security](https://developer.investec.com/security) (via search snippet). The Ruby client defines a `RateLimitError` class — [investec_open_api README](https://github.com/Investec-Developer-Community/investec_open_api/blob/master/README.md)
- [LIVE TEST 2026-12-10]
  - **Rate limits:** 15 back-to-back token requests all returned 200. No rate-limit headers appeared in responses.
  - **CORS:** a CORS preflight (`OPTIONS` with `Origin: https://example.com`) returned 200 with `Access-Control-Allow-Origin: https://example.com` (echoed), `Access-Control-Allow-Methods: GET, POST` and `Access-Control-Allow-Headers: origin, x-requested-with, accept, content-type, authorization`. `x-api-key` is not in the allowed-headers list, which matters only for browser calls to the token endpoint.
  - **Hosting:** DNS resolves `openapisandbox.investec.com`, then Cloudflare, then `investec-prod-sandbox.apigee.net`, then IP 52.51.190.112 (an AWS eu-west-1 range). Response header `x-fapi-interaction-id` is present.
  - **Data volume:** transactions for the main account spanned transactionDate 2026-09-10 to 2026-12-10 (263 posted items, about 90 days ending today). `postingDate` ran up to 2026-12-12, two days in the future. `actionDate` was today's date on every item. A 2020 date range returned 0 items. Pending transactions are dated today.
- The sandbox and production APIs are described as "carbon copies" of each other, per the community Postman collection author — [OfferZen: learnings from banking API](https://offerzen.com/blog/learnings-from-banking-api) (via search snippet)

### Inferences
- The sandbox regenerates transactions on a rolling window relative to the current date. Demos will always show "recent" activity, but exact items and amounts may change between days, so don't hard-code expected values in tests.
- Balance (33607.16) does not reconcile with the transactions' `runningBalance` values. Treat the balance and transactions as independent mock data.

### Gaps
- No official production rate-limit numbers.

## 5. Official or community SDKs, Postman collections and GitHub examples

### Takeaway
Investec publishes no official SDK. Community options include a Python client (`investec-api-python`), Node wrappers (`investec-openapi`, `investec-api`), Ruby (`investec_open_api`, which has the sandbox credentials), PHP, Go, Clojure and Elixir clients. There is also a community Postman collection linked from the wiki. For a single Lambda, plain `urllib`/`requests` is simpler than any SDK.

### Cited Findings
- Python: [tailucas/investec-api-python](https://github.com/tailucas/investec-api-python) is on PyPI as [investec-api-python](https://pypi.org/project/investec-api-python). It supports sandbox switching via a `use_sandbox` parameter and covers the account scope plus a limited card scope. A companion sample app runs an integration test against the sandbox: [tailucas/investec-pb-app](https://github.com/tailucas/investec-pb-app)
- Ruby (community org): [Investec-Developer-Community/investec_open_api](https://github.com/Investec-Developer-Community/investec_open_api/blob/master/README.md). Its methods include `accounts`, `balance`, `transactions(fromDate,toDate)`, `pending_transactions` and `transfer_multiple`.
- Node: [barrymichaeldoyle/investec-openapi](https://www.github.com/barrymichaeldoyle/investec-openapi) ([README on unpkg v4.5.3](https://unpkg.com/investec-openapi@4.5.3/README.md)) and [FrikkieSnyman/investec-api](https://github.com/FrikkieSnyman/investec-api)
- Other languages: PHP [nikspyratos/investec-sdk-php](https://www.github.com/nikspyratos/investec-sdk-php), Go [t4ke0/investecOpenAPI](https://pkg.go.dev/github.com/t4ke0/investecOpenAPI), Clojure [walterl/investec-api](https://walterl.github.io/investec-api/walterl.investec-api.accounts.html), Elixir [hexdocs investec_open_api](https://hexdocs.pm/investec_open_api/InvestecOpenApi.html)
- The community wiki's quick start recommends forking a community Postman collection, with collections for the PB, CIB and programmable card APIs — [Community Wiki API quick start](https://investec.gitbook.io/programmable-banking-community-wiki/get-started/api-quick-start-guide)
- Community hub: [developer.investec.com/community](https://developer.investec.com/community); wiki source on [GitHub](https://github.com/Investec-Developer-Community/community-wiki/blob/main/get-started/api-quick-start-guide)

### Inferences
- How actively each community SDK is maintained as of 2026 was not checked. With only three GET calls, a dependency-free Python Lambda using `urllib.request` avoids packaging layers. The flow verified live today is: token POST, then accounts, balance and transactions GETs.

### Gaps
- The direct Postman workspace URL was not found.

## 6. Can the sandbox be reached from AWS Lambda in eu-west-2 and from a local machine without whitelisting?

### Takeaway
Yes. The sandbox was reached from a local machine with no whitelisting. It is a public Cloudflare/Apigee endpoint that resolved to an AWS eu-west-1 IP, so a Lambda in eu-west-2 with ordinary internet egress should reach it.

### Cited Findings
- [LIVE TEST 2026-12-10] Calls from a local machine on the public internet succeeded with no IP allow-listing. DNS goes through Cloudflare (`openapisandbox.investec.com.cdn.cloudflare.net`), then Apigee (`investec-prod-sandbox.apigee.net`), then 52.51.190.112.
- No IP whitelisting requirement is mentioned in the portal or wiki pages reviewed — [developer.investec.com/individuals](https://developer.investec.com/individuals); [Community FAQs](https://investec.gitbook.io/programmable-banking-community-wiki/feedback-and-support/community-faqs)

### Inferences
- eu-west-2 is inferred, not tested. A Lambda not attached to a VPC has internet egress by default. A Lambda inside a VPC needs a NAT gateway. Expect latency around 15–40 ms between the London and Ireland regions, plus Apigee overhead.
- 52.51.x.x is an AWS eu-west-1 range. This was not confirmed against AWS's ip-ranges.json.

### Gaps
- No test was run from an actual eu-west-2 Lambda.
