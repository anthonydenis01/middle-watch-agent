#!/usr/bin/env python3
"""CDK app. `cdk synth` prints the CloudFormation; nothing is created until `cdk deploy`.

The stack is environment-agnostic on purpose (no account lookups), so synth needs no AWS
credentials. Region is fixed to us-east-1 at deploy time (Billing metrics and CloudFront
certificates live there).
"""

import aws_cdk as cdk

from stacks import MiddleWatchStack

app = cdk.App()
MiddleWatchStack(
    app, "MiddleWatch",
    alarm_email=app.node.try_get_context("alarm_email") or "anthonydenis.agency@gmail.com",
    model_ids=app.node.try_get_context("model_ids")
    or ["anthropic.claude-haiku-5-5", "anthropic.claude-haiku-4-5"],
    collector_spot=str(app.node.try_get_context("collector_spot") or "true").lower() == "true",
    description="MiddleWatch: live AIS port watch, daily brief, self-grading eval",
)
cdk.Tags.of(app).add("project", "middlewatch")
app.synth()
