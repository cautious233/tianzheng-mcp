# Third-party components

This project retains the original MIT license of fanbingqian/tianzheng-mcp.

The selected Python files in src/t20_arch_mcp and the opening library, template request
and plot export tests incorporate MIT-licensed work from
[Yzm889/TianZheng-ai-plugin](https://github.com/Yzm889/TianZheng-ai-plugin/tree/16b8fbf4e37185eda51f0032f7edf3f6f166cc06/python),
commit 16b8fbf4e37185eda51f0032f7edf3f6f166cc06.
Copyright (c) 2026 dsh-t20-arch contributors. See [their license](src/t20_arch_mcp/LICENSE).

Local changes include binding to the existing desktop thread and drawing, restricting the
command runner, retaining only DOTE geometry in axis_grid, changing template scoping
to full paths, extending type aliases and providing separate, verified parking numbering.
The GUI/input driver, installer, MCP 2.x server and arbitrary natural-language executor
are not included. The command catalog is used only for parsing and preview.

The foreground plotting issue is also described in
[upstream pull request #2](https://github.com/Yzm889/TianZheng-ai-plugin/pull/2).
This project implements its own save, foreground plot and restore sequence for the
native plot engine and for the optional COM exporter. No PR branch was merged.

The Windows Python environment uses [pypdf](https://github.com/py-pdf/pypdf)
to assemble and inspect locally generated sheets. Install it separately as a
runtime dependency. The source archive does not include pypdf, the CAD host,
the T20 kernel or the installed door library.
