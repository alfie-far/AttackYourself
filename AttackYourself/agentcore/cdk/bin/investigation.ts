#!/usr/bin/env node
import { App } from 'aws-cdk-lib';
import { InvestigationUnitStack } from '../lib/investigation-unit-stack';
import { StackDescriptionStack } from '../lib/stack-description-stack';

const app = new App();
new InvestigationUnitStack(app, 'InvestigationUnit');
new StackDescriptionStack(app, 'StackDescription');
app.synth();
