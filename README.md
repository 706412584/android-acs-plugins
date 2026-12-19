# AndroidIDE-ACS 插件市场仓库

App 内「插件管理 → 市场」读取本仓库根目录的 [`index.json`](index.json)，按条目下载并安装
`.cgp` 插件包。插件包本身发布在本仓库的 `plugins-v1` Release 中；构建 App 时使用的下载入口是
`MirrorSources`（GitHub → 转发站 → Gitee 镜像）。

## 插件包格式

`.cgp` 是插件 APK，APK 根目录必须有 `plugin.json`（字段与 `plugin-api` 的
`PluginManifest` 一致）。示例：

```json
{
  "id": "example.my-plugin",
  "name": "My Plugin",
  "version": "1.0.0",
  "description": "一句话说明插件做什么",
  "name_zh": "可选：中文名称",
  "description_zh": "可选：中文说明",
  "author": "your-name",
  "main_class": "com.example.myplugin.MyPlugin",
  "min_ide_version": "1.0.0",
  "permissions": [],
  "extensions": []
}
```

构建方式见 AndroidIDE-ACS 的 `docs/PLUGIN_AUTHORING.md`（`./gradlew assemblePlugin`）。
可选的中文字段 `name_zh` / `description_zh` 会在生成 `index.json` 时写入
`nameZh` / `descriptionZh`，中文环境下 App 的市场与插件管理页优先显示它们。

## 投稿方式

### 1. PR（推荐）

```
plugins/<id>/plugin.json     # 包内同一份清单
plugins/<id>/<id>.cgp        # 插件包
```

提交 PR 后 CI 会检查 `plugin.json`、`id`、版本单调、包大小与 SHA-256；合并后自动更新
`index.json` 并发布 Release。

### 2. Issue 表单

不会 Git 的作者可以用 Issue 表单上传 `.zip`（GitHub 附件不支持 `.cgp`），机器人校验后自动开 PR。

### 3. 维护者代传

把插件包发给维护者，由维护者按第 1 种方式提交。

## 信任分级

- `verified`：维护者审核并写进 `.github/verified-plugins.txt`
- `community`：通过自动校验的社区投稿，未人工审核
- `disputed`：被举报/确认有问题，客户端显示风险并禁止安装

插件运行在宿主进程内，拥有宿主权限；只安装可信来源的插件。