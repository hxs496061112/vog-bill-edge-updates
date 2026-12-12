# Windows 在线更新

Windows 0.2.39 是旧版本长期使用的过渡入口，须由原 Windows 发布身份签署。它保留原扩展 ID、原公钥文件和安装目录，增加仅限本项目的稳定通道。首次通过 0.2.39 时自动续查一次。0.2.40 及以后直接检查稳定通道。失败后保留已安装的可用版本，重新加载可重试。

## 签名前复核

在独立检出目录重建，不在员工安装目录操作。核对准备脚本、补丁和 Actions 结果。安装包来自 v0.2.38，固定 SHA-256。四项差异分别为查看申诉、版本号、一次性续查、更新程序。其他文件与已签原版一致。

```powershell
curl.exe -fsSL --retry 3 -o employee.zip https://github.com/hxs496061112/vog-bill-edge-updates/releases/download/v0.2.38/vog-bill-installer.zip
python checks/prepare.py employee.zip
python checks/package.py
python checks/channel.py
python checks/channel_test.py
```

checks/bridge-request.b64 是过渡版清单的 Base64。解码后应与 win-check/pending/latest.json 的原始字节完全一致。SHA-256 为 e8a9f40de3dc2a634dee3e10cba7d7b838f6aa9323c44de405c49d3fce71db9a。原签名身份仅在 Windows 本机使用。严禁提交私钥、备份、账号、令牌或订单数据。

## 发布顺序

1. 验证 Mac 签名的 0.2.40 包，先在 codex/windows-stable 分支原子提交 latest.json 与 v0.2.40 目录中四个公开文件，保留历史目录。确认下载和 Windows 更新校验全部通过。
2. 过渡版经原证书签名后，在已审核的测试分支头上单独新增 approvals/v0.2.39.b64。此文件只包含 512 字符的 Base64 公共签名。提交消息须精确为 `Release Windows v0.2.39`。普通提交不发布。
3. 工作流核对两个通道、原签名、回滚、离线 Edge 页面及独立安装。四项附件回读一致才发布 GitHub Latest。发布后隔离模拟旧版经两次原生调用到达稳定通道。若有异常，检查发布状态及网络，不要重复覆盖发布。
4. 今后保持旧仓库 Latest 指向原签名过渡版，新版通过 codex/windows-stable 版本目录及根清单发布。Mac 签名只授权固定清单权限和不变的更新程序。更改更新程序或权限须另行审核并由 Windows 原发布身份授权。回滚使用原版机内备份，快速修复应发布更高版本号。
