<!-- layout: formula -->
<!-- appendix: 1 -->
<!-- 备注: 这一页平时不讲，属于被问到才翻的类型。先说清什么时候翻：如果有人追问 ω 到底有几个未知数，或者 $V$ 这两行是从哪来的，就翻它，指完就翻回去。
先指最上面那个矩阵：三个对角、三个交叉，一共**六个独立元素**，这就是六个未知数；再按顺序把它们拉成一列，就是 $b$。
停一下，让人自己数：一个视图贡献两行，三个视图六行，六个未知数配六个方程，刚好。为什么这么省？因为每视图那两条**约束**——一条说两个方向垂直，一条说两条范数相等——恰好各挤出一次。
为什么非要**三个视图**？一个视图只出两条，两个视图四条，盖不住五个自由度；三个视图六条才刚够，从第四个视图开始就是拿冗余去抗噪声。这也是张氏标定法要求多拍几张的根本原因，不是为了好看。
再看 $V$ 的两行来源：第一行来自「$h_1$ 转置乘 ω 乘 $h_2$ 等于零」，取 $v_{12}$；第二行取 $v_{11}$ 减 $v_{22}$，六个分量同位置作差。追问「为什么还嫌少」——答：**尺度吃掉一个自由度**，其实只有五个。 -->

## 附录　$\omega$ 的六个独立元素与 $V\boldsymbol b=\boldsymbol 0$

$$
\boldsymbol\omega=\begin{bmatrix}\omega_{11}&\omega_{12}&\omega_{13}\\ \omega_{12}&\omega_{22}&\omega_{23}\\ \omega_{13}&\omega_{23}&\omega_{33}\end{bmatrix},\qquad \boldsymbol b=\left(\omega_{11},\omega_{12},\omega_{22},\omega_{13},\omega_{23},\omega_{33}\right)^{\top} \tag{A-1}
$$

$$
\begin{aligned}
\boldsymbol h_i^{\top}\boldsymbol\omega\boldsymbol h_j&=\boldsymbol v_{ij}^{\top}\boldsymbol b\\[1pt]
\boldsymbol v_{ij}=\big(&h_{i1}h_{j1},\ h_{i1}h_{j2}{+}h_{i2}h_{j1},\ h_{i2}h_{j2},\\
&h_{i3}h_{j1}{+}h_{i1}h_{j3},\ h_{i3}h_{j2}{+}h_{i2}h_{j3},\ h_{i3}h_{j3}\big)^{\!\top}
\end{aligned} \tag{A-2}
$$

$$
V\boldsymbol b=\boldsymbol 0,\qquad V=\left[\,\boldsymbol v_{12}^{\top};\ \left(\boldsymbol v_{11}-\boldsymbol v_{22}\right)^{\top};\ \cdots\,\right]\in\mathbb{R}^{2N\times6} \tag{A-3}
$$

- 约束一 $\boldsymbol h_1^{\top}\boldsymbol\omega\boldsymbol h_2=0$ 取 $\boldsymbol v_{12}$ 一行；约束二 $\boldsymbol h_1^{\top}\boldsymbol\omega\boldsymbol h_1=\boldsymbol h_2^{\top}\boldsymbol\omega\boldsymbol h_2$ 取 $\boldsymbol v_{11}-\boldsymbol v_{22}$ 一行，6 个分量同位置作差、一个不漏（补充）
- 6 个元素只定到尺度（$\boldsymbol b$ 与 $\alpha\boldsymbol b$ 同为 $\omega$），实为 5 个自由度：3 视图的 6 个方程即够，真解取 $V$ 最小奇异向量

---

<!-- layout: formula -->
<!-- appendix: 1 -->
<!-- 备注: 这页也是被问到才翻：有人问「$b$ 解出来了，$K$ 怎么算回来」的时候翻它，不主动讲，讲完立刻回到正文，别把它讲成正文的一节。
**这一页开口第一句必须先讲前提**：下面这套只在倾斜因子 $s=0$ 时成立，也就是像素轴严格垂直、$f_x$ 与 $f_y$ 同尺度，MATLAB 默认 `EstimateSkew=false` 就是这个情形。如果有人问「$s\neq0$ 怎么办」——答：那份推导更一般，课堂不展开，本页只保证标准情形能讲清。
还要先交代一句：**完整推导与几何动机已经排在正文第 16 页**，这里只留**实现要点**，别在这儿重讲一遍，指回去就行。
先划清一条界线：**Cholesky 分解做在 ω 的逆上**，不做在 ω 本身，这两者别搞混。先记住那条恒等式，ω 的逆等于 $K$ 乘 $K$ 转置；第 (2) 步先把 ω 除以 $\omega_{33}$，把尺度钉成 1，这一步必须排在 Cholesky **之前**，不然解出来的 $K$ 还差一个比例。
停在第 (4) 步：为什么 $L$ 转置正好是 $K$？因为 $s=0$ 时 $K$ 转置是**下三角**，又恰好是 ω 逆的 $LL$ 转置因子，而下三角因子**唯一**，所以不是凑。最后再代回 $K_{33}=1$，得到标准的上三角 $K$。
这里还有**顺序感**：先钉尺度、再分解、再取转置、最后归一，四步一步都不能换位置，换了就出错，而且错得不明显——解出来的 $K$ 看着像样，量纲却差一个因子。
下面那块是**外参**：$\lambda$ 只保证 $r_1$ 长度为 1，$r_3$ 靠叉积补齐，但仍不严格正交，还要投影回旋转群。追问「为什么非要正交化」——答：不正交，三角化就带系统误差。 -->

## 附录　由 $\boldsymbol b$ 还原 $K$，再由 $H$ 反解外参

$$
\begin{aligned}
&\text{(2)}\quad \boldsymbol\omega\leftarrow\boldsymbol\omega/\omega_{33}\quad\left(\text{先按 }\omega_{33}=1\text{ 归一}\right)\\
&\text{(3)}\quad \boldsymbol\omega^{-1}=LL^{\top}\quad\left(\text{Cholesky：}\boldsymbol\omega\text{ 正定}\Rightarrow L\text{ 唯一、下三角}\right)\\
&\text{(4)}\quad K=L^{\top}\quad\left(s=0\text{ 时 }K^{\top}\text{ 就是那个唯一的下三角因子}\right)
\end{aligned} \tag{A-4}
$$

$$
\begin{aligned}
\lambda&=\frac{1}{\left\|K^{-1}\boldsymbol h_1\right\|},\qquad \boldsymbol r_1=\lambda K^{-1}\boldsymbol h_1,\qquad \boldsymbol r_2=\lambda K^{-1}\boldsymbol h_2\\
\boldsymbol r_3&=\boldsymbol r_1\times\boldsymbol r_2,\qquad \boldsymbol t=\lambda K^{-1}\boldsymbol h_3
\end{aligned} \tag{A-5}
$$

- 第 (2) 步必须排在 Cholesky **之前**，否则解出的 $K$ 差一个比例；第 (4) 步靠三角因子唯一性，不是凑；**完整推导与几何动机见正文第 16 页**（补充）
- 外参：$\lambda$ 只保证 $\|\boldsymbol r_1\|=1$；$\boldsymbol r_3$ 叉积补齐后仍不严格正交，须再取 $R\leftarrow UV^{\top}$
- **前提**：以上仅当倾斜因子 $s=0$（像素轴严格垂直，MATLAB 默认 `EstimateSkew=false`）时成立；$s\neq0$ 需更一般的分解（补充，不展开）

---

<!-- layout: table -->
<!-- appendix: 1 -->
<!-- 备注: 最后这页是一张**工具卡**，随时可翻，不当正文讲。什么情况下翻？有人问「SVD 到底在这里干嘛」，或者问 RQ 和 QR 差在哪，就翻这页，指完两行就收回去。
真被问到 SVD，只指第 3 行：它把矩阵拆成 $U$、$\Sigma$、$V$ 转置三块，本章两处用到——3.1 取**零空间**那个向量，3.2 把 $R$ **投影回正交**。用一句话解释它：把「排除掉不允许的形状之后、最接近的合法答案」找出来；噪声一进来，解就不再严格是旋转矩阵，靠它拉回去。
第 4 行 RQ 分解：$A$ 等于 $K$ 乘 $R$，上三角配正交，正好对上内参乘旋转。提醒一句，RQ 和 QR 只差一个**转置方向**，写代码最爱在这里翻车，抄别人代码前先看清它的约定。
最后一行 Cholesky：只对**正定**成立，用之前先按 $\omega_{33}=1$ **归一**。顺序与缘由跟正文第 16 页讲的是同一件事——先归一、再分解，别把它讲到两处不一样。这张卡的价值其实全在最后一列「使用注意」，考试和写代码翻车都出在那里，不在第二列。
追问「最小二乘注意什么」——答：各列先**统一量纲**，否则大数那列独吞权重。 -->

## 附录　线代工具卡：六件工具各管哪一步

| 工具 | 它是干嘛的 | 本章哪一步用到它 | 一条使用注意 |
| --- | --- | --- | --- |
| 最小二乘 | 超定组求最优近似解 | 3.1 与 3.3 解 $A\boldsymbol p=\boldsymbol 0$ | 各列先统一量纲 |
| 正交矩阵 | 只描述刚体旋转 | 3.2 的 $R\leftarrow UV^{\top}$ | 只留 $\det R=+1$ |
| SVD | 拆 $U\Sigma V^{\top}$ | 3.1 取零向量、3.2 正交化 | $\sigma$ 降序，末位即零空间 |
| RQ 分解 | 上三角乘正交，$A=KR$ | 3.2 拆出内参 $K$ | 与 QR 差一个转置方向 |
| 特征值/奇异值 | 方阵的谱 $A\boldsymbol v=\lambda\boldsymbol v$ | 3.1 尺度不变性（补充） | 非方阵只有奇异值 |
| Cholesky | 正定阵拆 $A=LL^{\top}$ | 正文第 16 页 $\boldsymbol\omega\to K$（附录上页只留实现要点） | 只对正定，先按 $\omega_{33}=1$ 归一 |
