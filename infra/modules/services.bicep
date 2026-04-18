// ============================================================================
//  services.bicep — resource-group-scoped module
//  Creates OpenAI, Speech (pri+bak), Key Vault, Postgres Flexible, Log Analytics, App Insights.
//  NOTE: Blob storage intentionally removed; binary blobs now live in Postgres (bytea).
// ============================================================================
targetScope = 'resourceGroup'

param primaryLocation string
param backupLocation string
param nameSuffix string
param deployerObjectId string

@description('Administrator login for the Postgres Flexible Server.')
param pgAdminUser string = 'its_admin'

@description('Administrator password for the Postgres Flexible Server. Provide via deploy.ps1.')
@secure()
param pgAdminPassword string

@description('Initial application database name.')
param pgDatabase string = 'its'

var openAiName     = 'its-openai-${nameSuffix}'
var speechPriName  = 'its-speech-pri-${nameSuffix}'
var speechBakName  = 'its-speech-bak-${nameSuffix}'
var kvName         = 'its-kv-${nameSuffix}'
var logName        = 'its-log-${nameSuffix}'
var appiName       = 'its-appi-${nameSuffix}'
var pgName         = toLower('its-pg-${nameSuffix}')

// ---------------------------------------------------------------------------
// Azure OpenAI + gpt-5-nano deployment
// ---------------------------------------------------------------------------
resource openAi 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: openAiName
  location: primaryLocation
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: openAiName
    publicNetworkAccess: 'Enabled'
  }
}

resource gpt5nano 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAi
  name: 'gpt-5-nano'
  sku: {
    name: 'GlobalStandard'
    capacity: 50
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'gpt-5-nano'
      version: '2025-08-07'
    }
    versionUpgradeOption: 'OnceCurrentVersionExpired'
    raiPolicyName: 'Microsoft.DefaultV2'
  }
}

// ---------------------------------------------------------------------------
// Azure Speech (ASR API) — primary + backup regions
// ---------------------------------------------------------------------------
resource speechPri 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: speechPriName
  location: primaryLocation
  kind: 'SpeechServices'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: speechPriName
    publicNetworkAccess: 'Enabled'
  }
}

resource speechBak 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: speechBakName
  location: backupLocation
  kind: 'SpeechServices'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: speechBakName
    publicNetworkAccess: 'Enabled'
  }
}

// ---------------------------------------------------------------------------
// PostgreSQL Flexible Server (application data + blob bytea storage)
// ---------------------------------------------------------------------------
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: pgName
  location: primaryLocation
  sku: {
    name: 'Standard_B2s'
    tier: 'Burstable'
  }
  properties: {
    version: '16'
    administratorLogin: pgAdminUser
    administratorLoginPassword: pgAdminPassword
    storage: {
      storageSizeGB: 64
      autoGrow: 'Enabled'
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: { mode: 'Disabled' }
    network: {
      publicNetworkAccess: 'Enabled'
    }
  }
}

// Open firewall to all Azure services (adjust for production: private endpoint preferred).
resource pgFwAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: pg
  name: 'AllowAllAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress:   '0.0.0.0'
  }
}

// App database.
resource pgDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: pg
  name: pgDatabase
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// ---------------------------------------------------------------------------
// Key Vault (RBAC) + role assignment
// ---------------------------------------------------------------------------
resource kv 'Microsoft.KeyVault/vaults@2024-11-01' = {
  name: kvName
  location: primaryLocation
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Enabled'
  }
}

// Key Vault Secrets Officer
var kvSecretsOfficer = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'

resource kvRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: kv
  name: guid(kv.id, deployerObjectId, kvSecretsOfficer)
  properties: {
    roleDefinitionId: resourceId('Microsoft.Authorization/roleDefinitions', kvSecretsOfficer)
    principalId: deployerObjectId
    principalType: 'User'
  }
}

// ---------------------------------------------------------------------------
// Log Analytics + Application Insights
// ---------------------------------------------------------------------------
resource logWs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logName
  location: primaryLocation
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource appi 'Microsoft.Insights/components@2020-02-02' = {
  name: appiName
  location: primaryLocation
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logWs.id
  }
}

// ---------------------------------------------------------------------------
// Outputs
// ---------------------------------------------------------------------------
output openAiEndpoint string = openAi.properties.endpoint
output openAiDeployment string = gpt5nano.name

output speechPrimaryEndpoint string = speechPri.properties.endpoint
output speechPrimaryRegion string = speechPri.location
output speechBackupEndpoint string = speechBak.properties.endpoint
output speechBackupRegion string = speechBak.location

output postgresHost string = pg.properties.fullyQualifiedDomainName
output postgresUser string = pgAdminUser
output postgresDatabase string = pgDatabase

output keyVaultName string = kv.name
output keyVaultUri string = kv.properties.vaultUri

output appInsightsConnection string = appi.properties.ConnectionString
output logWorkspaceId string = logWs.properties.customerId
