from __future__ import annotations

import inspect
import typing
from collections.abc import Callable
from dataclasses import dataclass
from typing import NotRequired

from pydantic import BaseModel, field_validator

from integrations_sdk.ebbot import Bot, Chat, Company, Message, User

ArgumentType = typing.Literal[
    "string",
    "integer",
    "number",
    "null",
    "boolean",
    "object",
    "array",
]


ChatHistory = list[Message]

EbbotArgument = typing.Literal[
    "message", "chat_history", "user", "bot", "company", "chat"
]

expectedTypes = {
    "message": Message,
    "chat_history": ChatHistory,
    "user": User,
    "bot": Bot,
    "company": Company,
    "chat": Chat,
}


def validate(arg: EbbotArgument, param: inspect.Parameter):
    actual = param.annotation
    if actual is not inspect._empty and actual is not expectedTypes[arg]:
        raise ValueError(
            f"Parameter '{arg}' must be annotated as {expectedTypes[arg]}, got {actual}"
        )


class LLMArgument(typing.TypedDict):
    required: bool
    description: str
    type: ArgumentType
    # properties: typing.Optional[str]


LLMArguments = dict[str, LLMArgument] | type[BaseModel] | dict

ResultType = type[BaseModel] | dict


@dataclass
class CompanyEnv:
    info: dict[str, str]
    secrets: dict[str, str]


FunctionEnv = CompanyEnv


@dataclass
class FieldInfo:
    label: str
    options: list[tuple[str, str]] | None = None
    translations: dict[str, FieldInfo] | None = None
    description: str | None = None
    depends_on: list[str] | None = None


InfoReturnType = dict[str, FieldInfo]
InfoCallback = (
    Callable[[FunctionEnv], InfoReturnType]
    | Callable[[FunctionEnv, dict[str, typing.Any]], InfoReturnType]
)


class EbbotComponent(BaseModel):
    name: str
    description: str
    ebbot_arguments: list[EbbotArgument]
    llm_arguments: LLMArguments
    call: typing.Callable
    env: list[str] = []
    secrets: list[str] = []
    result: ResultType | None = None
    errors: list[ResultType] = []
    info: InfoCallback | None = None
    displayName: str | None = None
    docs: str | None = None
    argumentDocs: dict[str, str] | None = None
    type: typing.Literal["workflow", "endeavour"] | None = "workflow"

    def llm_schema(self):
        properties: dict[str, typing.Any] = {}
        required: list[str] = []
        parameters = {}
        if isinstance(self.llm_arguments, type) and issubclass(
            self.llm_arguments, BaseModel
        ):
            parameters = self.llm_arguments.model_json_schema()
        elif isinstance(self.llm_arguments, dict):
            for arg_name, arg_schema in self.llm_arguments.items():
                properties[arg_name] = {
                    "description": arg_schema["description"],
                    "type": arg_schema["type"],
                }
                if arg_schema["required"]:
                    required.append(arg_name)
            parameters: dict[str, typing.Any] = {
                "type": "object",
                "additionalProperties": False,
                "properties": properties,
            }
            if required:
                parameters["required"] = required

        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": parameters,
            },
        }

    def result_schema(self) -> dict[str, typing.Any] | None:
        if not self.result:
            return None
        if isinstance(self.result, type) and issubclass(self.result, BaseModel):
            return self.result.model_json_schema()
        if isinstance(self.result, dict):
            return self.result

    def error_schema(self) -> list[dict[str, typing.Any]]:
        error_schemas = []
        for error in self.errors:
            if isinstance(error, type) and issubclass(error, BaseModel):
                error_schemas.append(error.model_json_schema())
            elif isinstance(error, dict):
                error_schemas.append(error)
        return error_schemas

    @field_validator("call", mode="after")
    @classmethod
    def check_callable_arguments(cls, value: typing.Callable, info):
        sig = inspect.signature(value)
        llm_arguments = info.data.get("llm_arguments", {})
        allowed_llm_arguments: dict = {}
        if isinstance(llm_arguments, type) and issubclass(llm_arguments, BaseModel):
            allowed_llm_arguments = llm_arguments.model_json_schema()["properties"]
        elif isinstance(llm_arguments, dict):
            allowed_llm_arguments = llm_arguments

        allowed = (
            set(info.data.get("ebbot_arguments", []))
            | set(allowed_llm_arguments)
            | {"env"}
        )
        for param in sig.parameters.values():
            if param.name not in allowed:
                raise ValueError(
                    f"Invalid parameter '{param.name}' in function '{value.__name__}'. Must be one of {sorted(allowed)}"
                )
        for ebbot_arg in info.data.get("ebbot_arguments", []):
            param = sig.parameters.get(ebbot_arg)
            if not param:
                continue
            validate(ebbot_arg, param)
        return value


class MessageDataDict(typing.TypedDict):
    type: typing.Literal["text"]
    text: str


class MessageResult(typing.TypedDict):
    type: typing.Literal["message"]
    message: MessageDataDict


class PatchUserData(typing.TypedDict, total=False):
    firstName: str
    lastName: str
    email: str


class PatchUserResult(typing.TypedDict):
    type: typing.Literal["patch_user"]
    data: PatchUserData


class StoreResult(typing.TypedDict):
    type: typing.Literal["store"]
    data: dict[str, typing.Any]


class SetTicketCreatedResult(typing.TypedDict):
    type: typing.Literal["set_ticket_created"]
    value: bool


Actions = list[MessageResult | PatchUserResult | StoreResult | SetTicketCreatedResult]


class ToolResult(typing.TypedDict):
    result: typing.Any
    actions: NotRequired[Actions]


def component(
    description: str,
    ebbot_arguments: list[EbbotArgument] | None = None,
    llm_arguments: LLMArguments | None = None,
    env: list[str] | None = None,
    secrets: list[str] | None = None,
) -> typing.Callable[[typing.Callable[..., ToolResult]], EbbotComponent]:
    def decorator(func: typing.Callable[..., ToolResult]) -> EbbotComponent:
        return EbbotComponent(
            name=func.__name__,
            description=description,
            ebbot_arguments=ebbot_arguments if ebbot_arguments is not None else [],
            llm_arguments=llm_arguments if llm_arguments is not None else {},
            secrets=secrets if secrets is not None else [],
            env=env if env is not None else [],
            call=func,
            type="endeavour",
        )

    return decorator


def workflow_action(
    description: str,
    result: ResultType,
    errors: list[ResultType] | None = None,
    env: list[str] | None = None,
    secrets: list[str] | None = None,
    arguments: LLMArguments | None = None,
    info: InfoCallback | None = None,
    display_name: str | None = None,
    docs: str | None = None,
    argument_docs: dict[str, str] | None = None,
) -> typing.Callable[[typing.Callable[..., typing.Any]], EbbotComponent]:
    def decorator(func: typing.Callable[..., typing.Any]) -> EbbotComponent:
        return EbbotComponent(
            name=func.__name__,
            description=description,
            ebbot_arguments=[],
            llm_arguments=arguments if arguments is not None else {},
            secrets=secrets if secrets is not None else [],
            env=env if env is not None else [],
            call=func,
            result=result,
            errors=errors if errors is not None else [],
            info=info,
            displayName=display_name,
            docs=docs,
            argumentDocs=argument_docs,
        )

    return decorator
