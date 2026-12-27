# 第二十轮复验

[交付结论](../第二十轮.md) · [五个反例](flags.json) · [核验输出节选](validation.txt) · [应用复验说明](../第十九轮/README.md)

完整解压可信的验收材料，保留同级的历轮目录。进入本目录，用 Python 3.12 标准库执行以下命令。将 D:/Folio 换成放有 Folio-source.zip、Folio-trial.zip 和 Folio-standalone.bundle 的目录。

~~~powershell
python -B -X utf8 verify_round.py --distribution D:/Folio
~~~

最后一行应为 `PASS R20 delivery controls and earlier evidence`。省略 --distribution 只检查离线记录，不能据此声称三个交付包已核对。脚本会建立临时文件并清理，不启动应用或数据库。

- [check_flags.py](check_flags.py)用五项错误输入执行新检查，并与已存的旧结果核对。旧结果采自改动前的第十九轮，当前命令不执行旧脚本。
- [check_mutations.py](check_mutations.py)遍历四份构建记录，改动单个值或删除字段，再检查两个重复键样本和四个非有限数值样本。
- [check_edited_files.py](check_edited_files.py)在文件副本上分别执行验收入口和交付入口，要求错误命令退出且最后一行包含预期字段或文件名，随后恢复并核对原始摘要。
- [verify_round.py](verify_round.py)串起上述检查与历轮离线检查。复验发生差异时，应先从历史包核对原始数据和版本，保留差异，不要为通过检查而重写清单。此清单只适用于当前冻结批次。
