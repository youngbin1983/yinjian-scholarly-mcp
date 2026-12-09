# yinjian-scholarly-mcp（引鉴科研文献核验 CLI & MCP 桥接工具）

零第三方依赖的 Python 标准库工具包，面向科研写作与 AI 编程助手（Claude Desktop / Cursor / Codex），提供**本地离线 BibTeX 与 LaTeX `\cite{}` 体检**，并可直连 [引鉴 YinJian](https://www.yinjiansci.com/) 的公开 MCP 接口（`https://www.yinjiansci.com/api/mcp`）执行真伪比对、撤稿红牌识别与论点反向找源。

[![CI](https://github.com/youngbin1983/yinjian-scholarly-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/youngbin1983/yinjian-scholarly-mcp/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/yinjian-scholarly-mcp.svg)](https://pypi.org/project/yinjian-scholarly-mcp/)
[![youngbin1983/yinjian-scholarly-mcp MCP server](https://glama.ai/mcp/servers/@youngbin1983/yinjian-scholarly-mcp/badges/score.svg)](https://glama.ai/mcp/servers/@youngbin1983/yinjian-scholarly-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English README](README.md) · [引鉴在线工作台](https://www.yinjiansci.com/) · [文献避坑实操专题目录](https://www.yinjiansci.com/guides/)

---

## 核心能力（本地零扣费 + 权威库直查）

1. **100% 本地离线预检（不联网、不传论文正文、不消耗额度）**：
   - 括号配平的 BibTeX 解析器，安全兼容嵌套 `{...}` 与 `@string` 宏；
   - 自动排查 **重复 cite key**、**缺失页码（`pages`）/DOI/年份/作者**、以及大模型常见假引文占位符（`10.0000/`、`TBD`、`????`）；
   - 联合 `.tex` 文稿自动扫描 **未定义引用导致的 `[?]` 键** 以及 **正文未引用冗余题录**。
2. **对接引鉴 MCP 权威交叉核验**：
   - 基于 **CrossRef / OpenAlex / PubMed / arXiv** 原始题录执行确定性真伪比对（绝不编造假文献）；
   - 返回撤稿红牌预警、施引原句（支持 / 提及 / 争议）与论断原文依据。

---

## 安装

需要 Python 3.10+（无任何第三方包依赖）：

```bash
pip install yinjian-scholarly-mcp
```

或从源码安装：

```bash
git clone https://github.com/youngbin1983/yinjian-scholarly-mcp.git
cd yinjian-scholarly-mcp
pip install -e .
```

---

## 快速上手

```bash
# 1. 本地离线体检 .bib 与 .tex 双向漏引（零联网、零费用）
yinjian-citecheck audit --bib references.bib --tex main.tex --strict

# 2. 查看全部本地 + 远端 MCP 工具列表
yinjian-citecheck tools

# 3. 核验单篇论文真伪与撤稿状态
yinjian-citecheck verify --title "Attention Is All You Need" --doi "10.48550/arXiv.1706.03762" --year 2017

# 4. 配合引鉴兑换码或会话令牌批量核验前 15 条题录
export YINJIAN_CDK="你的兑换码"
yinjian-citecheck audit --bib references.bib --verify-online --limit 15
```

### 在 Claude Desktop / Cursor / Codex 中挂载 stdio MCP

```json
{
  "mcpServers": {
    "yinjian": {
      "command": "yinjian-mcp",
      "args": [],
      "env": {
        "YINJIAN_CDK": "可选：填入兑换码或留空优先使用本地离线 audit_bibtex_text"
      }
    }
  }
}
```

---

## 延伸实操专题

- [Zotero 导出 BibTeX 缺页码、缺卷期与编码乱码修复](https://www.yinjiansci.com/guides/zotero-bibtex-missing-pages-fix/)
- [Overleaf / LaTeX 引用显示 `[?]` 与双向漏引排查](https://www.yinjiansci.com/guides/latex-cite-question-mark-undefined-references/)
- [豆包 / Kimi / DeepSeek 假文献与「真 DOI 冒名」排查方法](https://www.yinjiansci.com/guides/doubao-kimi-fake-reference-verification/)
- [投稿 IEEE / Elsevier / Springer 前 12 项合规审计清单](https://www.yinjiansci.com/guides/ieee-elsevier-pre-submission-reference-audit/)
- [硕博学位论文盲审前参考文献 5 条红线自查](https://www.yinjiansci.com/guides/phd-thesis-blind-review-citation-checklist/)
- [Glama MCP Server 目录页与在线 Inspector 调试](https://glama.ai/mcp/servers/@youngbin1983/yinjian-scholarly-mcp)
- [PyPI 软件包主页（`yinjian-scholarly-mcp`）](https://pypi.org/project/yinjian-scholarly-mcp/)
- [DevHunt 产品主页（YinJian 引鉴）](https://devhunt.org/tool/yinjian-)

## 协议与隐私

- 开源协议：MIT（见 [LICENSE](LICENSE)）。
- **隐私边界**：本地 `.bib`/`.tex` 解析全程在用户终端执行，绝不上传论文全文；远端联网核验仅传出题录元数据或短检索句，如需批量核验可按需选用引鉴官网（[yinjiansci.com](https://www.yinjiansci.com/)）`¥29 / ¥69 / ¥169` 永久买断核验包（零订阅自动续费）。
