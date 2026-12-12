# Windows 0.2.39 更新校验

本分支用于从原签名版 0.2.38 重建候选版本和测试。推送本分支只运行只读权限的测试。扩展通过 GitHub Releases 的 Latest 获取正式更新。员工不用下载本仓库，也不用更换扩展或重新安装。

## 在发布机复现

在独立的干净检出目录执行。先核对本次提交的 GitHub Actions 全部通过，检查 `checks/windows.patch` 和原开发目录是否有冲突，保留未发布的修改。确认正式版仍为 0.2.38、v0.2.39 未被占用。候选版本只改动 extension/bill.js 和清单版本号。

```powershell
curl.exe -fsSL --retry 3 -o employee.zip https://github.com/hxs496061112/vog-bill-edge-updates/releases/download/v0.2.38/vog-bill-installer.zip
python checks/prepare.py employee.zip
python checks/package.py
node checks/reload.cjs win-check/candidate/extension
```

每一步都应成功。准备脚本核对原版安装包和全部 27 个文件。新版清单位于 `win-check/pending/latest.json`，其 SHA-256 为 `25016c6d8838435b9dceca35f6091e286f782675099e6c040f960fb792d67ace`。

## 原发布机签名与验证

沿用原发布工具，对上述清单的原始字节进行原有格式的签名，生成 Base64 格式的 latest.sig。保留原扩展 ID、信任公钥、更新域名和安装目录。不要把私钥放入本仓库、对话或日志。原工具不支持独立签名时，可以在原开发项目应用已复核的差异，用原流程构建和签名，另行核对解压内容与 win-check/candidate 逐文件相同。原签名不可用时停止发布。

使用本分支生成的清单时，在 Windows 上用以下命令检查签名和升级。最后一个参数是签名结果文件的位置。

```powershell
python checks/package.py latest.sig
```

该命令调用原版 Windows 更新程序，在临时目录测试从 0.2.38 安装到 0.2.39，不注册系统服务或修改浏览器。旧签名必须被拒绝。只有通过验证才会生成 `win-check/verified`。此命令没有上传步骤。

## 发布检查

经授权正式发布时，沿用同一仓库的发布工具。先创建 v0.2.39 草稿，一次备齐 latest.json、latest.sig、vog-bill-update.zip、vog-bill-installer.zip。下载草稿附件核对散列，复核 Latest 仍是 0.2.38 后再发布为正式 Latest，旧版保留。发布后校验 Latest 入口的清单、版本固定链接的签名和更新包，在一台已安装在线更新版的 Windows Edge 上点“重新加载”确认版本和账单页。无需上传临时目录、账单数据或任何私密材料。
