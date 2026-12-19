"""Every AWS resource MiddleWatch uses, in one stack, one construct per component.

    Storage    data bucket (raw/ + processed/), lifecycle to Standard-IA after 30 days
    Site       private site bucket + CloudFront (Origin Access Control), /health rewrite
    Collector  VPC with public subnets only (no NAT), ECS Fargate Spot ARM task, 1 copy
    DailyJob   Lambda container image + EventBridge Scheduler at 11:07 UTC
    Ops        SNS email topic, alarms (feed quiet, job failed, billing), $20 budget

Least privilege: each role gets only the bucket prefixes and actions it uses, via grant_*.
"""

from __future__ import annotations

from pathlib import Path

import aws_cdk as cdk
from aws_cdk import (
    aws_budgets as budgets,
    aws_cloudfront as cf,
    aws_cloudfront_origins as origins,
    aws_cloudwatch as cw,
    aws_cloudwatch_actions as cw_actions,
    aws_ec2 as ec2,
    aws_ecr_assets as ecr_assets,
    aws_ecs as ecs,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_s3 as s3,
    aws_scheduler as scheduler,
    aws_scheduler_targets as targets,
    aws_sns as sns,
    aws_sns_subscriptions as subs,
    aws_ssm as ssm,
)
from constructs import Construct

ROOT = Path(__file__).resolve().parent.parent
KEY_PARAM = "/middlewatch/aisstream_api_key"  # SecureString, created by hand (browser 06)


class MiddleWatchStack(cdk.Stack):
    def __init__(self, scope: Construct, cid: str, *, alarm_email: str, model_ids: list[str],
                 collector_spot: bool = True, **kw) -> None:
        super().__init__(scope, cid, **kw)

        # ------------------------------------------------------------ Ops: alarm topic
        topic = sns.Topic(self, "Alarms", display_name="MiddleWatch alarms")
        topic.add_subscription(subs.EmailSubscription(alarm_email))
        notify = cw_actions.SnsAction(topic)

        # ------------------------------------------------------------ Storage
        data = s3.Bucket(
            self, "Data",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
            # Versioning: if anything ever overwrites a prediction file, the original is
            # still there. Old versions expire after 90 days (a few cents at our size).
            versioned=True,
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="raw-to-ia", prefix="raw/",
                    transitions=[s3.Transition(storage_class=s3.StorageClass.INFREQUENT_ACCESS,
                                               transition_after=cdk.Duration.days(30))]),
                s3.LifecycleRule(id="old-versions",
                                 noncurrent_version_expiration=cdk.Duration.days(90)),
            ],
        )

        # ------------------------------------------------------------ Site
        site_bucket = s3.Bucket(
            self, "SiteBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )
        rewrite = cf.Function(
            self, "Rewrite",
            code=cf.FunctionCode.from_inline(
                "function handler(event) {\n"
                "  var r = event.request;\n"
                "  if (r.uri === '/health') { r.uri = '/health.json'; }\n"
                "  else if (r.uri.endsWith('/')) { r.uri += 'index.html'; }\n"
                "  else if (!r.uri.includes('.')) { r.uri += '/index.html'; }\n"
                "  return r;\n"
                "}\n"),
            runtime=cf.FunctionRuntime.JS_2_0,
        )
        data_cache = cf.CachePolicy(
            self, "ShortCache", default_ttl=cdk.Duration.minutes(1),
            min_ttl=cdk.Duration.seconds(0), max_ttl=cdk.Duration.minutes(5))
        origin = origins.S3BucketOrigin.with_origin_access_control(site_bucket)
        dist = cf.Distribution(
            self, "Cdn",
            default_root_object="index.html",
            price_class=cf.PriceClass.PRICE_CLASS_100,
            default_behavior=cf.BehaviorOptions(
                origin=origin,
                viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                function_associations=[cf.FunctionAssociation(
                    function=rewrite, event_type=cf.FunctionEventType.VIEWER_REQUEST)],
                response_headers_policy=cf.ResponseHeadersPolicy.SECURITY_HEADERS,
            ),
            additional_behaviors={
                "/data/*": cf.BehaviorOptions(origin=origin, cache_policy=data_cache,
                                              viewer_protocol_policy=cf.ViewerProtocolPolicy
                                              .REDIRECT_TO_HTTPS),
                "/health.json": cf.BehaviorOptions(origin=origin, cache_policy=data_cache,
                                                   viewer_protocol_policy=cf.ViewerProtocolPolicy
                                                   .REDIRECT_TO_HTTPS),
            },
        )

        # ------------------------------------------------------------ Collector
        vpc = ec2.Vpc(
            self, "Vpc", max_azs=2, nat_gateways=0,  # NAT would be ~$32/month: never
            subnet_configuration=[ec2.SubnetConfiguration(
                name="public", subnet_type=ec2.SubnetType.PUBLIC, cidr_mask=24)],
            gateway_endpoints={"S3": ec2.GatewayVpcEndpointOptions(
                service=ec2.GatewayVpcEndpointAwsService.S3)},
        )
        cluster = ecs.Cluster(self, "Cluster", vpc=vpc, enable_fargate_capacity_providers=True)
        task = ecs.FargateTaskDefinition(
            self, "CollectorTask", cpu=256, memory_limit_mib=512,
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=ecs.CpuArchitecture.ARM64,
                operating_system_family=ecs.OperatingSystemFamily.LINUX),
        )
        key = ssm.StringParameter.from_secure_string_parameter_attributes(
            self, "AisKey", parameter_name=KEY_PARAM)
        collector_logs = logs.LogGroup(self, "CollectorLogs",
                                       retention=logs.RetentionDays.TWO_WEEKS,
                                       removal_policy=cdk.RemovalPolicy.DESTROY)
        task.add_container(
            "collector",
            image=ecs.ContainerImage.from_asset(
                str(ROOT), file="collector/Dockerfile", platform=ecr_assets.Platform.LINUX_ARM64),
            logging=ecs.LogDrivers.aws_logs(stream_prefix="collector", log_group=collector_logs),
            environment={"MW_RAW_BUCKET": data.bucket_name,
                         "MW_SITE_BUCKET": site_bucket.bucket_name},
            secrets={"AISSTREAM_API_KEY": ecs.Secret.from_ssm_parameter(key)},
            stop_timeout=cdk.Duration.seconds(30),
        )
        data.grant_put(task.task_role, "raw/*")
        site_bucket.grant_put(task.task_role, "health.json")
        sg = ec2.SecurityGroup(self, "CollectorSg", vpc=vpc, allow_all_outbound=True,
                               description="collector: outbound only, nothing inbound")
        ecs.FargateService(
            self, "Collector", cluster=cluster, task_definition=task, desired_count=1,
            assign_public_ip=True, security_groups=[sg],
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            min_healthy_percent=0, max_healthy_percent=100,  # never two websockets at once
            capacity_provider_strategies=[ecs.CapacityProviderStrategy(
                capacity_provider="FARGATE_SPOT" if collector_spot else "FARGATE", weight=1)],
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
        )
        quiet = cw.Alarm(
            self, "FeedQuiet",
            alarm_description="No AIS message received for 30 minutes",
            metric=cw.Metric(namespace="MiddleWatch", metric_name="MessagesReceived",
                             statistic="Sum", period=cdk.Duration.minutes(30)),
            threshold=1, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.LESS_THAN_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.BREACHING,
        )
        quiet.add_alarm_action(notify)
        quiet.add_ok_action(notify)

        # ------------------------------------------------------------ Daily job
        job_logs = logs.LogGroup(self, "JobLogs", retention=logs.RetentionDays.ONE_MONTH,
                                 removal_policy=cdk.RemovalPolicy.DESTROY)
        job = lambda_.DockerImageFunction(
            self, "DailyJob",
            code=lambda_.DockerImageCode.from_image_asset(
                str(ROOT), file="mw/Dockerfile.job", platform=ecr_assets.Platform.LINUX_ARM64),
            architecture=lambda_.Architecture.ARM_64,
            memory_size=2048, timeout=cdk.Duration.minutes(10),
            ephemeral_storage_size=cdk.Size.gibibytes(4),
            log_group=job_logs,
            retry_attempts=0,  # the scheduler owns retries
            environment={
                "MW_DATA_BUCKET": data.bucket_name,
                "MW_SITE_BUCKET": site_bucket.bucket_name,
                "MW_EMAIL_FROM": alarm_email, "MW_EMAIL_TO": alarm_email,
                "MW_SITE_URL": f"https://{dist.distribution_domain_name}",
                "MW_MODEL_ENABLED": "false",
            },
        )
        data.grant_read(job, "raw/*")
        data.grant_read_write(job, "processed/*")
        site_bucket.grant_read_write(job, "data/*")
        # Claude on Bedrock (Messages API, "bedrock-mantle"). One action only.
        # [ASSUMPTION: the per-model resource ARN format for bedrock-mantle is not confirmed
        # yet, so the resource is "*" for this single action. Tighten to the model ARNs
        # from the Bedrock console once the first call works; RUNBOOK step "tighten IAM".]
        job.add_to_role_policy(iam.PolicyStatement(
            actions=["bedrock-mantle:CreateInference"], resources=["*"]))
        self.model_ids = model_ids
        job.add_to_role_policy(iam.PolicyStatement(
            actions=["ses:SendEmail"],
            resources=[f"arn:aws:ses:{self.region}:{self.account}:identity/{alarm_email}"],
        ))
        scheduler.Schedule(
            self, "Daily",
            schedule=scheduler.ScheduleExpression.cron(minute="7", hour="11"),
            target=targets.LambdaInvoke(job, retry_attempts=2,
                                        max_event_age=cdk.Duration.hours(2)),
            description="MiddleWatch daily brief for the previous UTC day",
        )
        failed = cw.Alarm(
            self, "JobFailed", alarm_description="Daily job raised an error",
            metric=job.metric_errors(period=cdk.Duration.hours(1), statistic="Sum"),
            threshold=1, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        failed.add_alarm_action(notify)
        not_run = cw.Alarm(
            self, "JobDidNotRun", alarm_description="Daily job did not run in 26 hours",
            metric=job.metric_invocations(period=cdk.Duration.hours(26), statistic="Sum"),
            threshold=1, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.LESS_THAN_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.BREACHING,
        )
        not_run.add_alarm_action(notify)

        # ------------------------------------------------------------ Ops: money
        billing = cw.Alarm(
            self, "Billing20", alarm_description="Estimated charges over $20 this month",
            metric=cw.Metric(namespace="AWS/Billing", metric_name="EstimatedCharges",
                             dimensions_map={"Currency": "USD"}, statistic="Maximum",
                             period=cdk.Duration.hours(6)),
            threshold=20, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
        )
        billing.add_alarm_action(notify)
        budgets.CfnBudget(
            self, "Budget",
            budget=budgets.CfnBudget.BudgetDataProperty(
                budget_name="middlewatch-monthly", budget_type="COST", time_unit="MONTHLY",
                budget_limit=budgets.CfnBudget.SpendProperty(amount=20, unit="USD")),
            notifications_with_subscribers=[
                budgets.CfnBudget.NotificationWithSubscribersProperty(
                    notification=budgets.CfnBudget.NotificationProperty(
                        notification_type=kind, comparison_operator="GREATER_THAN",
                        threshold=100, threshold_type="PERCENTAGE"),
                    subscribers=[budgets.CfnBudget.SubscriberProperty(
                        subscription_type="EMAIL", address=alarm_email)])
                for kind in ("FORECASTED", "ACTUAL")],
        )

        cdk.CfnOutput(self, "SiteUrl", value=f"https://{dist.distribution_domain_name}")
        cdk.CfnOutput(self, "HealthUrl", value=f"https://{dist.distribution_domain_name}/health")
        cdk.CfnOutput(self, "DataBucket", value=data.bucket_name)
        cdk.CfnOutput(self, "SiteBucketName", value=site_bucket.bucket_name)
        cdk.CfnOutput(self, "DistributionId", value=dist.distribution_id)
