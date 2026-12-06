#!/usr/bin/env node
import { App } from 'aws-cdk-lib';
import { InvestigationUnitStack } from '../lib/investigation-unit-stack';
import { StackDescriptionStack } from '../lib/stack-description-stack';
import { HostedInvestigationStack } from '../lib/hosted-investigation-stack';

const app = new App();
new InvestigationUnitStack(app, 'InvestigationUnit');
new StackDescriptionStack(app, 'StackDescription');
new HostedInvestigationStack(app, 'HostedInvestigationDemo');
app.synth();
