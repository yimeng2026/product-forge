# PyPI 发布指南

本仓库的发行名是 **`product-forge-yimeng`**（import 包名仍是 `core` / `verticals`，不破坏现有代码）。
发布走 **PyPI Trusted Publishing**（GitHub Actions OIDC），流程里**不出现任何 password / API token**。

## 首次发布前必须完成的配置

在 PyPI 的 Project settings → **Publishing** → **Trusted publishers** 下，添加一条 pending publisher，字段如下：

| 字段 | 值 |
|------|----|
| **PyPI Project name** | `product-forge-yimeng` |
| **Owner** | `yimeng2026` |
| **Repository name** | `product-forge` |
| **Workflow name** | `publish.yml` |
| **Environment name** | `pypi` |

另外，仓库 Settings → Environments 下需要有一个名为 **`pypi`** 的 environment（没有的话，GitHub 在 workflow 第一次引用时会提示创建；直接用默认设置即可，不需要审批、不需要 secrets）。

## 触发方式

`.github/workflows/publish.yml` 支持两种触发：

1. **手动**：GitHub Actions → "Publish to PyPI" → Run workflow
2. **打 release**：GitHub 上把一个 tag 发布成正式 Release（draft 不算）

## 本地发布演练（不实际上传到 PyPI）

```bash
python -m venv .venv
.venv/bin/pip install --upgrade pip build twine
.venv/bin/python -m build
.venv/bin/twine check dist/*
# 想传到 TestPyPI 看效果：
.venv/bin/python -m pip install twine
.venv/bin/twine upload --repository testpypi dist/*
```

## 版本号策略

版本号由 `core/__init__.py` 中的 `__version__` 决定，pyproject.toml 通过 `tool.setuptools.dynamic.version = { attr = "core.__version__" }` 自动读取。
每次合入主分支后，在 `core/__init__.py` 里 bump 版本号，然后打 git tag 并创建 Release 触发发布。

## 安全说明

- `publish.yml` 只申请 `permissions.id-token: write`，**没有** `contents: write` 等其他权限。
- 不使用 `TWINE_PASSWORD`、`PYPI_TOKEN` 等任何 secrets。
- 发布动作完全由 PyPI Trusted Publisher 的 OIDC 校验保护：只有 `yimeng2026/product-forge` 仓库里跑的 `publish.yml`、且声明 `environment: pypi` 的 workflow 才能成功上传。
