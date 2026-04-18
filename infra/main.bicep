// ============================================================================
//  Improved_Transcript_Summary — subscription-scoped deployment
//  Provisions:
//    * Azure OpenAI + gpt-5-nano deployment (API service)
//    * Azure Speech Services — primary + backup (ASR API service)
//    * PostgreSQL Flexible Server (app DB + binary blob storage as bytea)
//    * Key Vault (RBAC)
//    * Log Analytics + Application Insights
// ============================================================================
targetScope = 'subscription'

@description('Resource group name (fixed by project).')
param rgName string = 'Improved_Transcript_Summary'

@description('Primary Azure region for OpenAI + Postgres + KV + monitoring.')
param primaryLocation string = 'southeastasia'

@description('Backup region for the second Speech account.')
param backupLocation string = 'eastasia'

@description('Short, lowercase, unique suffix (3–8 chars) used inside resource names.')
@minLength(3)
@maxLength(8)
param nameSuffix string = toLower(substring(uniqueString(subscription().id, rgName), 0, 8))

@description('Principal ID that should receive Key Vault Secrets Officer role (deploy identity).')
param deployerObjectId string

@description('PostgreSQL admin login.')
param pgAdminUser string = 'its_admin'

@description('PostgreSQL admin password (supply from deploy.ps1; stored nowhere in source).')
@secure()
param pgAdminPassword string

@description('Application database name on the Postgres server.')
param pgDatabase string = 'its'

resource rg 'Microsoft.Resources/resourceGroups@2024-11-01' = {
  name: rgName
  location: primaryLocation
  tags: {
    project: 'Improved_Transcript_Summary'
    managedBy: 'bicep'
  }
}

module services './modules/services.bicep' = {
  name: 'services-${nameSuffix}'
  scope: rg
  params: {
    primaryLocation: primaryLocation
    backupLocation: backupLocation
    nameSuffix: nameSuffix
    deployerObjectId: deployerObjectId
    pgAdminUser: pgAdminUser
    pgAdminPassword: pgAdminPassword
    pgDatabase: pgDatabase
  }
}

output resourceGroupName string = rg.name

output openAiEndpoint string = services.outputs.openAiEndpoint
output openAiDeployment string = services.outputs.openAiDeployment

output speechPrimaryEndpoint string = services.outputs.speechPrimaryEndpoint
output speechPrimaryRegion string = services.outputs.speechPrimaryRegion
output speechBackupEndpoint string = services.outputs.speechBackupEndpoint
output speechBackupRegion string = services.outputs.speechBackupRegion

output postgresHost string = services.outputs.postgresHost
output postgresUser string = services.outputs.postgresUser
output postgresDatabase string = services.outputs.postgresDatabase

output keyVaultName string = services.outputs.keyVaultName
output keyVaultUri string = services.outputs.keyVaultUri

output appInsightsConnection string = services.outputs.appInsightsConnection
output logWorkspaceId string = services.outputs.logWorkspaceId
