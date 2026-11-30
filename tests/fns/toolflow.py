from typing import Any, Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

from integrations_sdk.component import (
    FieldInfo,
    FunctionEnv,
    workflow_action,
)
from integrations_sdk.triggers import (
    GetEnvFn,
    GetSubscriptionsByNameFn,
    GetSubscriptionsFn,
    TriggerEvents,
    TriggerMetadata,
    with_triggers,
    workflow_trigger,
)
from integrations_sdk.workflow import Subscription


class Result(BaseModel):
    result: str = Field(description="The end result")


class HelloError(BaseModel):
    message: str


@workflow_action(
    description="Say hello.",
    result=Result,
    errors=[HelloError, {"type": "string"}],
    display_name="Say hello",
    docs="How the say_hello action works",
    arguments={
        "name": {
            "required": True,
            "type": "string",
            "description": "Ask the user about their name. Let the user verify it is correct before proceeding.",
        }
    },
    argument_docs={
        "name": "The name of the person to greet.",
    },
)
def say_hello(name: str) -> Result:
    return Result(result=f"Hello {name}")


class HelloArguments(BaseModel):
    name: str


@workflow_action(
    description="Say hello pydantic",
    result=Result,
    arguments=HelloArguments,
)
def say_hello_pydantic(name: str) -> Result:
    return Result(result=f"Hello {name}")


class WorkflowResult(BaseModel):
    name: str


@workflow_action(
    description="Say hello workflow",
    result=Result,
    arguments=HelloArguments,
)
def say_hello_workflow(name: str) -> WorkflowResult:
    return WorkflowResult(name=name)


@workflow_action(
    description="Say hello, the good old fashioned way",
    result=Result.model_json_schema(),
    secrets=["secret"],
    env=["notSecret"],
    arguments={
        "name": {
            "required": True,
            "type": "string",
            "description": "Ask the user about their name. Let the user verify it is correct before proceeding.",
        }
    },
)
def say_hello_without_pydantic(name: str) -> dict:
    return Result(result=f"Hello {name}").model_dump()


def info(env: FunctionEnv):
    return {
        "word": FieldInfo(
            label="What a label it is",
            description="A more detailed description",
            options=[
                (env.info["notSecret"], "Very not secret"),
                (env.secrets["secret"], "Very secret"),
            ],
        )
    }


@workflow_action(
    description="Say one of the selected words",
    result=Result.model_json_schema(),
    secrets=["secret"],
    env=["notSecret"],
    arguments={
        "word": {
            "required": True,
            "type": "string",
            "description": "Ask the user about their name. Let the user verify it is correct before proceeding.",
        }
    },
    info=info,
)
def say_a_word(word: str) -> dict:
    return Result(result=f"This is the word: {word}").model_dump()


def cascading_info(env: FunctionEnv, selected: dict[str, Any]):
    return {
        "lesson": FieldInfo(
            label="Lesson",
            options=[(selected.get("module", ""), "Selected module")],
            depends_on=["module"],
        )
    }


@workflow_action(
    description="Select a lesson from a module",
    result=Result.model_json_schema(),
    arguments={
        "module": {
            "required": True,
            "type": "string",
            "description": "The selected module.",
        },
        "lesson": {
            "required": True,
            "type": "string",
            "description": "The selected lesson.",
        },
    },
    info=cascading_info,
)
def select_lesson(module: str, lesson: str) -> dict:
    return Result(result=f"Selected {module}: {lesson}").model_dump()


class SecretEnvironmentPollution(BaseModel):
    secret: str
    notSecret: str


@workflow_action(
    description="Say hello with secrets and env",
    result=SecretEnvironmentPollution,
    secrets=["secret"],
    env=["notSecret"],
    arguments={
        "password": {
            "required": True,
            "type": "string",
            "description": "The secret password is required to reveal all our secrets.",
        }
    },
)
def say_hello_with_secret_and_env(
    password: str, env: FunctionEnv
) -> SecretEnvironmentPollution:
    if password == "currywurst":
        return SecretEnvironmentPollution(
            secret=env.secrets["secret"], notSecret=env.info["notSecret"]
        )
    else:
        return SecretEnvironmentPollution(secret="Notreally", notSecret="Notreally")


class HookData(BaseModel):
    messageId: str
    message: str


class HookDataWithEnv(BaseModel):
    option: str
    secret: str


installInstructions = "Docs on point, README magic"


@workflow_trigger(
    description="Message received",
    result=HookData,
    installInstructions=installInstructions,
    docs="How the hook_trigger trigger works",
)
def hook_trigger(dispatch, app: FastAPI):
    @app.post("/hook-trigger/{subscriptionId}")
    def hook_trigger(subscriptionId: str, data: HookData):
        metadata = TriggerMetadata(
            referenceId=data.messageId,
            data={"message": data.message},
        )
        dispatch(subscriptionId, data, metadata)


@workflow_trigger(
    description="env, secrets from connection",
    result=HookDataWithEnv,
    connectionEnv=["notSecret"],
    connectionSecrets=["secret"],
    installInstructions=installInstructions,
)
def hook_trigger_env_secret(dispatch, app: FastAPI, getEnv: GetEnvFn):
    @app.post("/hook-trigger-env-secret/{subscriptionId}")
    def hook_trigger_secret_env(subscriptionId: str):
        env = getEnv(subscriptionId)
        dispatch(
            subscriptionId,
            HookDataWithEnv(option=env.info["notSecret"], secret=env.secrets["secret"]),
        )


class TriggerEnv(BaseModel):
    option: str


class SecretEnv(BaseModel):
    secret: str


@workflow_trigger(
    description="env, secrets from connection",
    result=HookData,
    triggerOptions=TriggerEnv,
    triggerSecrets=SecretEnv,
    installInstructions=installInstructions,
)
def hook_trigger_own_env_secret(dispatch, app: FastAPI, getEnv: GetEnvFn):
    @app.post("/hook-trigger-own-env/{subscriptionId}")
    def hook_trigger_secret_env(subscriptionId: str):
        env = getEnv(subscriptionId)
        dispatch(
            subscriptionId,
            {"option": env.info["option"], "secret": env.secrets["secret"]},
        )


@workflow_trigger(
    description="",
    result=HookData,
    installInstructions=installInstructions,
)
def on_created(dispatch, app: FastAPI, events: TriggerEvents):
    def call_me_on_created(subscription: Subscription):
        subscription.options = {"extra_prop": "Property prop"}
        return subscription

    events.on_created(call_me_on_created)


@workflow_trigger(
    description="",
    result=HookData,
    installInstructions=installInstructions,
)
def on_created_fail(dispatch, app: FastAPI, events: TriggerEvents):
    def call_me_on_created(subscription: Subscription):
        raise RuntimeError("No, not like that")

    events.on_created(call_me_on_created)


def post_install_instructions(sub: Subscription, _):
    return f"install instructions for subscription subscription {sub.id}"


@workflow_trigger(
    description="",
    result=HookData,
    installInstructions=installInstructions,
    postInstallInstructions=post_install_instructions,
)
def post_install_instructions_trigger(dispatch):
    pass


class MultiSubOptions(BaseModel):
    name: str


@workflow_trigger(
    description="",
    result=HookData,
    triggerOptions=MultiSubOptions,
)
def multisub_trigger(
    dispatch, app: FastAPI, getEnv: GetEnvFn, getSubscriptions: GetSubscriptionsFn
):
    @app.get("/endpoint")
    def multisub_endpoint():
        for sub in getSubscriptions():
            env = getEnv(sub.id)
            dispatch(sub.id, HookData(messageId=sub.id, message=env.info["name"]))


@with_triggers(["hook_trigger", "hook_trigger_own_env_secret"])
def triggers(
    dispatch, getEnv: GetEnvFn, app: FastAPI, getSubscriptions: GetSubscriptionsByNameFn
):
    class Payload(BaseModel):
        type: Literal["hook_trigger", "hook_trigger_secret"]
        messageId: str
        message: str

    @app.post("/multiple-triggers")
    def shared_fn(payload: Payload):
        if payload.type == "hook_trigger":
            for subscription in getSubscriptions("hook_trigger"):
                return dispatch(
                    subscription.id,
                    HookData(messageId=payload.messageId, message=payload.message),
                )
        for subscription in getSubscriptions("hook_trigger_own_env_secret"):
            env = getEnv(subscription.id)
            dispatch(
                subscription.id,
                {"option": env.info["option"], "secret": env.secrets["secret"]},
            )
