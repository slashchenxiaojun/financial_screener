# Financial Screener (M2 Pro Optimized) 🚀

这是一个基于 Python 的金融筛选器项目，已针对 Apple Silicon (M2 Pro) 芯片进行原生性能优化。项目使用 `Miniforge/Mamba` 进行环境管理，确保在 `arm64` 架构下高速运行。

## 🛠 环境配置

### 1. 前置要求

* **硬件**: Apple Silicon (M1/M2/M3 系列)
* **包管理器**: [Homebrew](https://brew.sh/)
* **环境引擎**: Miniforge (提供原生 `mamba` 加速)

### 2. 环境安装

在项目根目录下，使用配置文件创建专有的 `fs_env` 环境：

```bash
# 创建环境（自动识别 environment.yml）
mamba env create -f environment.yml

# 激活环境
mamba activate fs_env

```

### 3. 依赖维护

本项目采用“声明式”依赖管理。**请勿直接使用 `pip install**`，应通过修改 `environment.yml` 后执行更新：

```bash
# 修改 environment.yml 后同步环境
mamba env update -f environment.yml --prune

```

---

## 📂 项目结构

```text
financial_screener/
├── main.py              # 程序入口
├── .env                 # 环境变量（需手动创建，包含数据库及 API Token）
├── environment.yml      # 环境配置文件
├── my_libs/             # 自定义核心库
│   ├── __init__.py
│   ├── config_loader.py # 配置加载器 (dotenv)
│   └── ...
└── ...

```

---

## 🚀 运行说明

### 1. 配置文件

在运行前，请确保根目录下存在 `.env` 文件，格式如下：

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=postgres
DB_USER=postgres
DB_PASSWORD=your_password
TUSHARE_API_TOKEN=your_token

```

### 2. 执行程序

确保 VS Code 解释器已选择 `~/.local/share/mamba/envs/fs_env/bin/python`。

```bash
# 激活环境并运行
eval "$(mamba shell hook --shell zsh)"
mamba activate fs_env
python main.py

```

---

## ⚠️ 开发注意事项 (M2 Pro 避坑指南)

* **架构检查**: 确保 `python -c "import platform; print(platform.machine())"` 输出为 `arm64`。
* **VS Code 设置**: 若自动激活失败，请检查 `.vscode/settings.json` 中的 `python.defaultInterpreterPath` 是否指向正确的 mamba 环境路径。
* **本地包导入**: `my_libs` 作为本地包，在 `main.py` 中导入时请确保运行路径在根目录。



