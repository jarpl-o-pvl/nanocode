"""Claude Code-style single-prompt interface for NanoCode."""

from __future__ import annotations

import shutil
import sys

from . import APP_NAME, __version__
from .agents import AI_TITLES, build_agents
from .ai import AIError, AIPool, build_pool
from .config import Config, data_dir
from .slang import parse_intent
from .splash import show_splash
from .ui import Console, Thinking
from .utils import short
from .workflow import InstallWorkflow

ASK_SYSTEM_PROMPT = """Ты — NanoCode, дружелюбный ИИ-помощник в терминале Linux.
Отвечай на языке пользователя. Пиши кратко и по делу, без лишнего вступления.
Ты умеешь объяснять, советовать и помогать с Linux, программами и командами.
В этом режиме у тебя нет доступа к терминалу: не утверждай, что что-то установил или выполнил.
Если пользователь просит установить программу, он может просто написать в строку запроса,
например: «Скачай мне Майнкрафт».
"""

EXIT_WORDS = {"/exit", "/quit", "exit", "quit", "выход", "q"}
CLEAR_WORDS = {"/clear", "clear", "очистить"}
MODEL_WORDS = {"/models", "/model", "модели"}
AGENT_WORDS = {"/agents", "агенты"}
HELP_WORDS = {"/help", "help", "справка", "?"}
INSTALL_PREFIXES = ("/install ", "/nano ", "!install ", "!установи ")


def route_request(text: str) -> str:
    """Choose the mode for one input line: "install" or "ask"."""
    cleaned = (text or "").strip()
    if not cleaned:
        return "ask"
    local = parse_intent(cleaned, assume_install=False)
    if local.question or cleaned.endswith("?"):
        return "ask"
    if local.install or local.recognized:
        return "install"
    return "ask"


def create_pool(con: Console, cfg: Config, *, quiet: bool = False) -> AIPool | None:
    if not quiet:
        con.step("Проверяю бесплатные ИИ-модели…")
        con.log("Проверяю доступные бесплатные ИИ-модели")
    try:
        with Thinking(con):
            pool = build_pool(cfg)
    except AIError as exc:
        con.error(str(exc))
        return None
    if not quiet:
        print_pool_status(con, pool)
    return pool


def print_pool_status(con: Console, pool: AIPool) -> None:
    con.info(
        f"ИИ готов: {pool.unique_model_count} уникальных бесплатных моделей "
        "на 5 ИИ-ролей."
    )
    for note in pool.discovery_notes:
        con.dim(f"  {note}")


def print_pool(con: Console, pool: AIPool) -> None:
    con.line("ИИ-роли NanoCode:", "bold")
    for worker in pool.workers:
        con.line(
            f"  AI-{worker.slot + 1} {worker.title:<13} "
            f"{worker.route.provider}:{worker.route.model}"
        )
    con.info(f"Уникальных бесплатных моделей: {pool.unique_model_count} из 5.")
    if pool.unique_model_count < 5:
        con.dim(
            "  Чтобы все 5 ИИ были разными, выполните «nanocode setup» "
            "(бесплатный ключ OpenRouter) или запустите Ollama с локальными моделями."
        )


def print_agents_overview(con: Console) -> None:
    con.header("NanoCode · 5 ИИ и 50 агентов")
    agents = build_agents()
    for sup in range(5):
        group = [agent for agent in agents if agent.supervisor == sup]
        scouts = sum(1 for a in group if a.kind == "scout")
        thinkers = sum(1 for a in group if a.kind == "thinker")
        runners = sum(1 for a in group if a.kind == "runner")
        con.line(f"AI-{sup + 1} {AI_TITLES[sup]} — {len(group)} агентов", "bold")
        con.dim(
            f"    поисковиков: {scouts}, аналитиков: {thinkers}, исполнителей: {runners} · "
            f"id: ai{sup + 1}-*"
        )
    con.line()
    con.line("Итого: 5 ИИ × 10 = 50 агентов.", "green")
    con.info("25 поисковиков — ищут пакеты и команды в официальных репозиториях Arch и AUR.")
    con.info("15 аналитиков — 5 ИИ-аналитиков, 5 оценщиков и 5 аудиторов безопасности.")
    con.info("10 исполнителей — 5 проверяющих окружение и 5 запускающих выбранный вариант.")
    con.dim("Только один подтверждённый вариант запускается; ИИ не генерирует shell-команды.")


def answer_once(con: Console, pool: AIPool, question: str) -> int:
    messages = [
        {"role": "system", "content": ASK_SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    con.log(f"Вопрос ИИ: «{short(question, 120)}»")
    try:
        with Thinking(con):
            answer, route = pool.ask(
                messages, preferred_slot=0, max_tokens=1000, temperature=0.4
            )
    except AIError as exc:
        con.log(f"Ошибка ИИ: {short(str(exc), 120)}")
        con.error(str(exc))
        return 1
    con.log(f"Ответ от {route.provider}:{route.model} — {len(answer)} симв.")
    con.line(answer)
    return 0


class NanoCodeREPL:
    """One prompt line at the bottom; answers and install logs appear above it."""

    PROMPT = "❯ "

    def __init__(
        self,
        config: Config,
        console: Console | None = None,
        *,
        pool: AIPool | None = None,
        workflow: InstallWorkflow | None = None,
    ) -> None:
        self.config = config
        self.console = console or Console()
        self.pool = pool
        self._fixed_workflow = workflow
        self.workflow: InstallWorkflow | None = None
        self.history: list[dict[str, str]] = [{"role": "system", "content": ASK_SYSTEM_PROMPT}]
        self._readline = None
        self._history_file = None

    # ------------------------------------------------------------------ run
    def run(self) -> int:
        con = self.console
        self._print_banner()
        self._setup_readline()
        if self.pool is None:
            self.pool = create_pool(con, self.config)
            if self.pool is None:
                return 1
        else:
            print_pool_status(con, self.pool)
        if self._fixed_workflow is not None:
            self.workflow = self._fixed_workflow
        else:
            self.workflow = InstallWorkflow(
                config=self.config, pool=self.pool, console=con
            )
        while True:
            self._draw_prompt()
            try:
                text = con.ask("").strip()
            except EOFError:
                con.line()
                self._save_history()
                return 0
            except KeyboardInterrupt:
                con.line()
                self._save_history()
                return 0
            if not text:
                continue
            self._add_readline_history(text)
            if self._handle_line(text):
                self._save_history()
                return 0

    # -------------------------------------------------------------- routing
    def _handle_line(self, text: str) -> bool:
        con = self.console
        lowered = text.strip().lower()
        if lowered in EXIT_WORDS:
            con.info("До встречи.")
            return True
        if lowered in CLEAR_WORDS:
            self.history = [{"role": "system", "content": ASK_SYSTEM_PROMPT}]
            con.info("Контекст очищен.")
            return False
        if lowered in MODEL_WORDS:
            print_pool(con, self.pool)
            return False
        if lowered in AGENT_WORDS:
            print_agents_overview(con)
            return False
        if lowered in HELP_WORDS:
            self._print_help()
            return False
        for prefix in INSTALL_PREFIXES:
            if lowered.startswith(prefix):
                request = text.strip()[len(prefix) :].strip()
                if not request:
                    con.warn("Напишите название программы: /install blender")
                    return False
                self._run_install(request)
                return False
        if text.startswith("/"):
            con.warn(f"Неизвестная команда {text.split()[0]}. Введите /help.")
            return False
        if route_request(text) == "install":
            self._run_install(text)
            return False
        self._answer(text)
        return False

    def _run_install(self, request: str) -> None:
        con = self.console
        con.log(f"Установка: «{short(request, 100)}»")
        try:
            self.workflow.run(request)
        except KeyboardInterrupt:
            con.line()
            con.warn("Операция прервана.")
        except AIError as exc:
            con.log(f"Ошибка ИИ: {short(str(exc), 120)}")
            con.error(str(exc))

    def _answer(self, question: str) -> None:
        con = self.console
        con.log(f"Вопрос ИИ: «{short(question, 120)}»")
        try:
            with Thinking(con):
                answer, route = self.pool.ask(
                    [*self.history, {"role": "user", "content": question}],
                    preferred_slot=0,
                    max_tokens=1000,
                    temperature=0.4,
                )
        except AIError as exc:
            con.log(f"Ошибка ИИ: {short(str(exc), 120)}")
            con.error(str(exc))
            return
        con.log(f"Ответ от {route.provider}:{route.model} — {len(answer)} симв.")
        con.line()
        con.line("◆ NanoCode", "bold")
        con.line(answer)
        con.line()
        self.history.append({"role": "user", "content": question})
        self.history.append({"role": "assistant", "content": answer})
        if len(self.history) > 13:
            self.history = [self.history[0], *self.history[-12:]]

    # ---------------------------------------------------------------- output
    def _print_banner(self) -> None:
        con = self.console
        con.line()
        show_splash(con, __version__)
        con.line()
        con.line(f"◆ {APP_NAME} {__version__}", "bold")
        con.dim("  Терминальный ИИ: вопросы и установка программ в Arch Linux.")
        con.dim("  Пишите запрос одной строкой: «Скачай мне Майнкрафт» или вопрос.")
        con.dim(
            "  /help — команды · /models — ИИ · /agents — 50 агентов · "
            "/clear — новый диалог · /exit — выход"
        )
        con.dim("  Мини-лог: время │ действие — всё, что делает NanoCode.")

    def _print_help(self) -> None:
        con = self.console
        con.line("Команды", "bold")
        con.line("  просто текст       вопрос к ИИ или установка: «Скачай мне Майнкрафт»")
        con.line("  /install <текст>   принудительно запустить установку")
        con.line("  /models            показать 5 ИИ-ролей и бесплатные модели")
        con.line("  /agents            показать 5 ИИ и 50 агентов")
        con.line("  /clear             очистить контекст диалога")
        con.line("  /exit              выход (также Ctrl+D или Ctrl+C)")
        con.dim(
            "  Мини-лог «время │ действие» показывает, что делает NanoCode сейчас; "
            "«thinking •••» — ожидание ответа ИИ."
        )
        con.dim(
            "  Служебные команды оболочки: nanocode setup, nanocode doctor, "
            "nanocode agents, nanocode --help"
        )

    def _draw_prompt(self) -> None:
        con = self.console
        width = shutil.get_terminal_size((80, 24)).columns
        width = max(24, min(width, 100))
        con.line("─" * width, "dim")
        label = self.PROMPT
        try:
            label.encode(getattr(con.out, "encoding", None) or "utf-8")
        except (UnicodeEncodeError, LookupError):
            label = "> "
        if con.color:
            label = con._c(label.strip(), "1;36") + " "
        con.raw(label)

    # ------------------------------------------------------------- readline
    def _setup_readline(self) -> None:
        if self.console.inp is not sys.stdin or not sys.stdin.isatty():
            return
        try:
            import readline
        except ImportError:
            return
        self._readline = readline
        try:
            path = data_dir() / "history"
            path.parent.mkdir(parents=True, exist_ok=True)
            self._readline = readline
            try:
                path = data_dir() / "history"
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists():
                    readline.read_history_file(str(path))
                readline.set_history_length(500)
                try:
                    readline.parse_and_bind("set enable-bracketed-paste on")
                except Exception:
                    pass
                self._history_file = path
            except OSError:
                self._readline = None
                self._history_file = None
        except OSError:
            self._readline = None
            self._history_file = None

    def _add_readline_history(self, text: str) -> None:
        if self._readline is None:
            return
        try:
            self._readline.add_history(text)
        except Exception:
            pass

    def _save_history(self) -> None:
        if self._readline is None or self._history_file is None:
            return
        try:
            self._readline.write_history_file(str(self._history_file))
        except OSError:
            pass


__all__ = [
    "ASK_SYSTEM_PROMPT",
    "CLEAR_WORDS",
    "EXIT_WORDS",
    "MODEL_WORDS",
    "NanoCodeREPL",
    "answer_once",
    "create_pool",
    "print_agents_overview",
    "print_pool",
    "print_pool_status",
    "route_request",
]
