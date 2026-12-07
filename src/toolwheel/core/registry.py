"""Operations are plain data. A backend module declares them; the UI only ever sees the
registry, so contributors can add formats without touching any UI code."""

from __future__ import annotations

import enum
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .capabilities import Capabilities
from .config import Options
from .formats import DIR, kind_of, stem_of


class Category(enum.Enum):
    CONVERT = "convert"
    TOOL = "tool"
    ACTION = "action"


ANY = "*"  # accepts every file kind, including folders


@dataclass
class Context:
    """What a command builder gets for one job."""

    inputs: list[Path]
    workdir: Path  # empty temp dir; write every result in here
    caps: Capabilities
    options: Options

    @property
    def src(self) -> str:
        return str(self.inputs[0])

    @property
    def kind(self) -> str:
        return kind_of(self.inputs[0])

    @property
    def stem(self) -> str:
        return stem_of(self.inputs[0])

    def out(self, ext: str | None = None) -> str:
        """Path for the single result file inside the work dir."""
        return str(self.workdir / f"{self.stem}.{ext or self.kind}")

    def tool(self, name: str) -> list[str]:
        return self.caps.tool(name)


Command = list[str]
Builder = Callable[[Context], Sequence[Command]]
Func = Callable[[Context], None]


@dataclass(frozen=True, eq=False)
class Operation:
    id: str
    category: Category
    label: str
    inputs: frozenset[str]
    needs: tuple[str, ...] = ()
    build: Builder | None = None  # external command pipeline, run in order
    func: Func | None = None  # in-process work, run on a worker thread
    run: Callable | None = None  # UI action handler (Category.ACTION only)
    output_ext: str | None = None  # None: keep the input's kind
    suffix: str = ""  # "photo (compressed).jpg"
    group: str = ""  # sub-ring label when a ring gets crowded
    icon: str = "text-x-generic-symbolic"
    multi: bool = False  # one job receives every selected file
    min_inputs: int = 1
    progress: str | None = None  # "ffmpeg": parse -progress output
    exclusive: str | None = None  # jobs sharing a key never run concurrently
    collect: str = "auto"  # "auto" | "folder": how results are moved out of the work dir
    priority: int = 0  # lower wins when two ops produce the same thing
    keywords: tuple[str, ...] = ()
    available: Callable[[Capabilities], bool] | None = None
    input_filter: Callable[[str, Capabilities], bool] | None = None

    def is_available(self, caps: Capabilities) -> bool:
        if not caps.has_all(self.needs):
            return False
        return self.available(caps) if self.available else True

    def accepts(self, kinds: Sequence[str], caps: Capabilities) -> bool:
        if len(kinds) < self.min_inputs:
            return False
        if ANY not in self.inputs:
            for kind in kinds:
                if kind not in self.inputs:
                    return False
                if self.input_filter and not self.input_filter(kind, caps):
                    return False
        elif DIR in kinds and self.category is not Category.ACTION and not self.multi:
            # Folders only go to ops that bundle (archives) or to actions.
            return False
        if self.category is Category.CONVERT and self.output_ext and all(
            k == self.output_ext for k in kinds
        ):
            return False
        return True

    def matches(self, query: str) -> bool:
        query = query.lower()
        return query in self.label.lower() or any(query in k for k in self.keywords) or (
            bool(self.output_ext) and query in self.output_ext
        )


@dataclass
class Registry:
    ops: dict[str, Operation] = field(default_factory=dict)

    def add(self, *ops: Operation) -> None:
        for op in ops:
            if op.id in self.ops:
                raise ValueError(f"duplicate operation id: {op.id}")
            self.ops[op.id] = op

    def get(self, op_id: str) -> Operation:
        return self.ops[op_id]

    def __iter__(self):
        return iter(self.ops.values())

    def __len__(self) -> int:
        return len(self.ops)

    def for_files(
        self, paths: Iterable[Path], caps: Capabilities
    ) -> dict[Category, list[Operation]]:
        """Available operations for these files, grouped by category, deduplicated:
        when two backends offer the same result the lower ``priority`` wins."""
        kinds = [kind_of(p) for p in paths]
        result: dict[Category, list[Operation]] = {c: [] for c in Category}
        if not kinds:
            return result
        chosen: dict[tuple, Operation] = {}
        order: list[tuple] = []
        for op in self.ops.values():
            if not op.accepts(kinds, caps) or not op.is_available(caps):
                continue
            key = (op.category, op.label, op.output_ext, op.suffix)
            if key not in chosen:
                order.append(key)
                chosen[key] = op
            elif op.priority < chosen[key].priority:
                chosen[key] = op
        for key in order:
            op = chosen[key]
            result[op.category].append(op)
        return result

    def locked(self, caps: Capabilities) -> dict[str, int]:
        """Missing tools and how many operations each would unlock."""
        counts: dict[str, int] = {}
        for op in self.ops.values():
            for name in caps.missing(op.needs):
                counts[name] = counts.get(name, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def make_jobs_inputs(op: Operation, paths: list[Path]) -> list[list[Path]]:
    """Split the selection into per-job input lists."""
    return [paths] if op.multi else [[p] for p in paths]
