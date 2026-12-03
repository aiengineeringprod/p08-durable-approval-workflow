# Azure deployment (reference, not validated here)

`main.bicep` describes the target shape: an internal Container Apps API, Azure Database for
PostgreSQL Flexible Server 16, and an Azure OpenAI account with a chat deployment.

**Status:** not compiled, deployed or tested. Azure was not reachable from the verification
environment. Treat this as a starting point to review, not a deployment record.

## Before you deploy

- Build and push the API image from `backend/Dockerfile`. The UI (`frontend/Dockerfile`) needs its
  own ingress wiring to reach the internal API; verify that before exposing it.
- Pass `postgresAdminPassword` and `authKeysJson` from Key Vault or a secure parameter file. Never
  commit them. `AUTH_KEYS` must contain random keys of at least 32 characters.
- The template passes the Azure OpenAI key through a Container Apps secret. The code does not yet
  use managed-identity tokens for the model call; that is a deferred item in the main README.
- Set `AZURE_OPENAI_CHAT_DEPLOYMENT` to the deployment name created by the template.

## Deploy (outline)

```bash
az group create --name rg-p08-approval --location westeurope
az deployment group create --resource-group rg-p08-approval --template-file deploy/azure/main.bicep \
  --parameters apiImage="$ACR.azurecr.io/p08-api:$TAG" postgresAdminPassword="$PG_PASSWORD" \
               authKeysJson="$AUTH_KEYS_JSON"
```

Run `az bicep build --file deploy/azure/main.bicep` first. That check was not run here.
