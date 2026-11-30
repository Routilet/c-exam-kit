## 像标准库一样使用板子

C Exam Kit 将常用板子封装在一个头文件中。编写程序时引用头文件，像使用标准库一样直接调用函数；提交时，组装器自动补入实际用到的函数及其依赖，组装成独立的 C 程序。无需反复复制板子或手动处理依赖。工具只组装已有代码，不替你编写答题程序，也不使用 AI。

@assemble_demo

## 准备文件

[下载本手册对应版本的模板 ZIP](@template_zip)，解压得到 ExamTemplate。也可从源码附录复制各文件，自行建立同样的目录结构。

@figure files

每开始一道新题，复制一份模板文件夹，以题号命名。

## 编写与提交

在 main.c 中编写程序，查阅函数参考，按需调用函数。单独编译运行 main.c，使用样例测试。完成答题后，单独编译运行 kit/assemble.c，打开组装后的 output/submit.c，检查并提交全部源码。

@figure flow

需要修改时，始终修改 main.c，重新测试并组装。submit.c 只是组装后的提交副本。每个 C 文件单独编译，不要将多个 main 函数加入同一个工程。

## 自动插入调试语句

调试时常用 printf 查看变量。observe.c 根据变量声明旁的 @obs 标记，在相关语句后自动插入调试代码。保存 main.c，单独编译运行 kit/observe.c，再编译运行 output/debug.c。

@observe_demo

[L6] 等前缀对应原始 main.c 的行号。观察信息经 stderr 输出，与正常 stdout 分离。可直接调整 debug.c 的观察语句；修改原程序则应回到 main.c，再运行 kit/observe.c 添加调试语句。提交时无需删除 @obs 标记。

## 观察标记速查

在声明后添加 @obs，自动识别类型。循环变量和函数形参使用块注释。

@code
int sum = 0;         // @obs
int a[100] = {0};    // @obs
for (int i = 0 /* @obs */; i < n; i++) {
    // ...
}
void swap(int *a /* @obs */, int *b /* @obs */) {
    int t = *a; *a = *b; *b = t;
}
@endcode

@default_table

@observe_table

观察工具不补充初始值。未初始化的数据可能产生异常输出或未定义行为。异常值及 [WARN] 提示会突出显示；不支持颜色的终端仍保留文本标记。数组长度超限时显示请求长度和容量，不主动越界。复杂语法可在 debug.c 中手动补充。

## 使用约定

@conventions
