# Windows 0.2.39 更新与发布

现有员工端继续访问同一个 GitHub Releases Latest。普通提交只执行测试，不会更新员工版本。所有正式更新必须通过原签名校验。本仓库只接受公开的签名结果，严禁提交私钥、证书备份、口令、令牌或真实账单数据。

## 普通检查

从固定散列的原版 0.2.38 安装包重建候选版，核对全部 27 个文件。本次只修改 extension/bill.js 和清单版本。Windows 测试在独立临时目录调用原版更新器，检查正常升级、签名不匹配时保护旧文件，以及 Edge 账单页面。可在本地干净检出目录复现打包。

```powershell
curl.exe -fsSL --retry 3 -o employee.zip https://github.com/hxs496061112/vog-bill-edge-updates/releases/download/v0.2.38/vog-bill-installer.zip
python checks/prepare.py employee.zip
python checks/package.py
```

待签清单为 win-check/pending/latest.json。原始字节的 SHA-256 应为 `25016c6d8838435b9dceca35f6091e286f782675099e6c040f960fb792d67ace`。

## 正式发布

1. 维护者确认测试通过、差异已审核、原版仍为 0.2.38，使用原发布身份在本地签署已核对的清单。签名算法为 RSA PKCS#1 v1.5 与 SHA-256。保留原扩展 ID 和公钥。
2. 对本次已测试的提交只添加 `approvals/v0.2.39.b64`，内容为原签名工具生成的 latest.sig（单行 512 字符的 Base64 公开签名），提交消息精确为 `Release Windows v0.2.39`。仅指定的发布分支会执行。不要在未经批准时提交此消息或签名。
3. Windows 先验证原始签名和模拟安装，再在独立环境重新构建。只有两次验证均通过才会用 GitHub Actions 令牌创建草稿。四项附件回读一致且正式版本没有变化，才会发布为 Latest。原发布标签保留，遇到既有标签或草稿时停止并人工核对，不覆盖。
4. 发布后使用 Windows 临时安装从原 GitHub Latest 入口在线升级并复核 27 个文件。如果这一步失败，先检查发布状态和下载，不重复推送，不盲目降级。

以后更新需要根据上一正式版同步调整基准版本、测试、校验散列、发布版本和批准路径，再签署对应新清单。原签名留在维护端，员工无需处理任何发布文件。
