"""Validated, inert controller task models; issue text is never executable."""
from __future__ import annotations
from dataclasses import dataclass,asdict
from enum import Enum
import hashlib,re

class ControllerState(str,Enum):
    DISABLED='DISABLED';POLLING='POLLING';PAUSED='PAUSED';ISSUE_SEEN='ISSUE_SEEN';DUPLICATE='DUPLICATE';PREFLIGHT_REQUIRED='PREFLIGHT_REQUIRED';PREFLIGHT_PASSED='PREFLIGHT_PASSED';WORKTREE_READY='WORKTREE_READY';INTAKE_READY='INTAKE_READY';WAITING_APPROVAL='WAITING_APPROVAL';FAILED='FAILED';STOPPED='STOPPED'

class TaskKind(str,Enum):
    AUDIT='AUDIT';TEST='TEST';DOCUMENT='DOCUMENT';CODE_CHANGE='CODE_CHANGE';REVIEW='REVIEW'

@dataclass(frozen=True)
class RepositoryConfig:
    owner:str;name:str;default_branch:str='main';labels:tuple[str,...]=('controller-approved',);enabled:bool=True
    def validate(self):
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',self.owner) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',self.name):raise ValueError('INVALID_REPOSITORY')
        if not re.fullmatch(r'[A-Za-z0-9_.\-/]{1,120}',self.default_branch):raise ValueError('INVALID_BRANCH')
        if any(not re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}',x) for x in self.labels):raise ValueError('INVALID_LABEL')
        return self

@dataclass(frozen=True)
class IssueEnvelope:
    owner:str;repo:str;number:int;updated_at:str;title:str;body_hash:str;labels:tuple[str,...];task_kind:TaskKind
    @classmethod
    def create(cls,config,number,updated_at,title,body,task_kind=TaskKind.AUDIT,labels=()):
        config.validate()
        if not isinstance(number,int) or number<=0:raise ValueError('INVALID_ISSUE_NUMBER')
        if len(title)>300 or len(body)>200000:raise ValueError('ISSUE_TOO_LARGE')
        if not isinstance(updated_at,str) or not updated_at:raise ValueError('INVALID_ISSUE_TIME')
        if not isinstance(task_kind,TaskKind):task_kind=TaskKind(task_kind)
        return cls(config.owner,config.name,number,updated_at,title.strip(),hashlib.sha256(body.encode()).hexdigest(),tuple(labels),task_kind)
    @property
    def fingerprint(self):return hashlib.sha256(f'{self.owner}/{self.repo}#{self.number}|{self.updated_at}|{self.body_hash}'.encode()).hexdigest()
    def safe_dict(self):return asdict(self)|{'task_kind':self.task_kind.value,'fingerprint':self.fingerprint}

def safe_slug(value,max_len=48):
    s=re.sub(r'[^A-Za-z0-9_-]+','-',str(value)).strip('-_').lower()[:max_len].strip('-_')
    if not s:raise ValueError('EMPTY_SAFE_SLUG')
    return s

def allowed_issue_task(issue,config):
    config.validate()
    return issue.owner==config.owner and issue.repo==config.name and any(x in config.labels for x in issue.labels)
