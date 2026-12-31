"""Optional stdio tools for local media skimming."""

from pathlib import Path

from .pipeline import skim_batch, skim_one


def run_mcp_server() -> None:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("MCP support requires installing 'vidskim[mcp]'.") from exc

    server = FastMCP("vidskim")

    @server.tool()
    def vidskim_read(
        source: str,
        ocr: bool = True,
        max_frames: int = 12,
        max_chars: int = 12000,
        no_cache: bool = False,
    ) -> str:
        """Return the transcript and keyframe context for a file or URL."""
        result = skim_one(
            source,
            ocr=ocr,
            max_frames=max_frames,
            max_chars=max_chars,
            no_cache=no_cache,
        )
        return Path(result.context_md_path).read_text(encoding="utf-8")

    @server.tool()
    def vidskim_batch(target: str, concurrency: int = 3, ocr: bool = True) -> str:
        """Return a Markdown index for a directory or text list of sources."""
        _, index, _ = skim_batch(target, concurrency=concurrency, ocr=ocr)
        return index.read_text(encoding="utf-8")

    @server.tool()
    def vidskim_doctor() -> dict:
        """Check local media tools, OCR, models, and custom fetchers."""
        from .cli import doctor_report

        return doctor_report()

    server.run(transport="stdio")
