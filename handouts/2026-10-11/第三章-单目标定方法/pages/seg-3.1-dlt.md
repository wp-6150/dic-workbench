<!-- layout: figure -->

## 3.1　DLT 的输入：一组已知的三维点与它们的像素

![图3.1 用于相机标定的已知几何对象（立方体）](../../../../app/static/figures/fig-3-1.png)

- 标定物的尺寸与特征点位置经精确测量，其上每点的世界坐标 $\tilde{\boldsymbol X}_w^{(i)}$ 是已知数（毫米）
- 用待标定相机拍下它，检测同一批点得到像素 $\tilde{\boldsymbol m}^{(i)}=(u^{(i)},v^{(i)},1)^{\top}$

<!-- 备注: 开场先问一句：标定到底需要准备什么？答案不是一台好相机，而是一个**已知几何**——一个「自己长什么样已经知道」的东西。
看这张图，立方体就摆在桌上。它凭什么有用？因为它三个面互相垂直，每条棱的长度是你拿尺子量过的——这一句话等于免费送你一批**三维坐标**，板上每个特征点的世界坐标都成了已知数，单位是毫米。所谓**世界坐标系**，说白了就是把原点钉在这个立方体的某个角上，从此所有点都有了门牌号。
所以 DLT 的输入从来不是「一张图」，而是一组**点对**：每个点在三维里有一个已知坐标，在图像上有一个测出来的像素。左边一列已知，右边一列观测，缺一条都算不下去。停一下记住这件事，因为后面所有公式都只在处理这个点对。
可能被追问标定物的**测量误差**怎么办——答：它不是白噪声，会直接传进投影矩阵，最后表现为**重投影误差**，所以标定物才要做得准。 -->

---

<!-- layout: formula -->

## 3.1　消去齐次尺度：一个点对给出两条分数方程

$$
\begin{cases}u^{(i)}=\dfrac{p_{11}X_w^{(i)}+p_{12}Y_w^{(i)}+p_{13}Z_w^{(i)}+p_{14}}{p_{31}X_w^{(i)}+p_{32}Y_w^{(i)}+p_{33}Z_w^{(i)}+p_{34}}\\v^{(i)}=\dfrac{p_{21}X_w^{(i)}+p_{22}Y_w^{(i)}+p_{23}Z_w^{(i)}+p_{24}}{p_{31}X_w^{(i)}+p_{32}Y_w^{(i)}+p_{33}Z_w^{(i)}+p_{34}}\end{cases} \tag{3-1}
$$

- 由 $s\tilde{\boldsymbol m}=P\tilde{\boldsymbol X}_w$ 两边同除第三行，未定尺度 $s$ 当场被约掉
- 两条方程**共用同一个分母** $p_{3\bullet}^{\top}\tilde{\boldsymbol X}_i$，这是下一步能化成线性的关键（补充）

<!-- 备注: 这一页只讲一件事：**尺度是怎么没的**，这是全章第一个技术动作，我慢一点。
先写左上角那个 s 乘 m̃ 等于 P 乘 X̃。这个 s 不是笔误，是**齐次坐标**的坏习惯带来的：同一个像点可以写成任意倍数，它天生不唯一，不除掉它后面根本没法算，因为你永远不知道解出来的是哪一个倍数。
看底下那两条式子，做法就是两边同时除以第三行那个数。左边第三行除完变成 1，右边第三行除自己也变成 1，s 当场被约掉，剩下两个普通的分数方程。注意这个括号里分母出现两次——两条方程共用**同一个分母**，这是下一页能把问题化成线性的伏笔，这页我先按住不展开，展开就抢了下一页的戏。
一个像素坐标乘以任何常数，表示的还是同一个点。所以等式左右同除以第三行表达式，那个讨厌的**未知尺度 s** 就当场被约掉。后面我们根本不需要知道 s 是多少，只需要用**旋转矩阵的几何性质**去挖约束。
顺便把这页和上一页接上：上一页说输入是一组**点对**，这一页就把每个点对写成了两条方程，一个点换两条，这是本章**最划算的一次兑换**。可能被追问「这个除法什么时候会失效」——答：分母为零就失效，它对应的其实是深度，点落到相机背后或无穷远时就会翻车。 -->

---

<!-- layout: formula -->

## 3.1　每个点两行：$A$ 的两行结构与 $A\boldsymbol p=\boldsymbol 0$

$$
\begin{bmatrix}\tilde{\boldsymbol X}_i^{\top}&\boldsymbol 0^{\top}&-u^{(i)}\tilde{\boldsymbol X}_i^{\top}\\ \boldsymbol 0^{\top}&\tilde{\boldsymbol X}_i^{\top}&-v^{(i)}\tilde{\boldsymbol X}_i^{\top}\end{bmatrix}\begin{bmatrix}\boldsymbol p_1\\ \boldsymbol p_2\\ \boldsymbol p_3\end{bmatrix}=\begin{bmatrix}0\\0\end{bmatrix}
$$

$$
A\boldsymbol p=\boldsymbol 0,\qquad A=\begin{bmatrix}\boldsymbol a_u^{(1)\top}\\ \boldsymbol a_v^{(1)\top}\\ \vdots\\ \boldsymbol a_u^{(n)\top}\\ \boldsymbol a_v^{(n)\top}\end{bmatrix}\in\mathbb{R}^{2n\times 12} \tag{3-2}
$$

- 两边乘分母再移项，对 $\boldsymbol p=(p_{11},\dots,p_{34})^{\top}\in\mathbb{R}^{12}$ **全是线性**的，这才是 Linear 的由来
- 前 4 格物点坐标、中 4 格补零、后 4 格物点坐标乘负观测值；第一行管 $u$、第二行管 $v$

<!-- 备注: **板书顺序**是这样的：先写单个点那两行，再把 n 个点摞成 A，指着 A 说 n 个点就是 2n 行，A 是 **2n 行 12 列**。
看第一行：它动的是 u，所以最后一格挂负的 u；看第二行：它动的是 v，最后一格就挂负的 v；中间那 4 格**补零**，因为第一行压根不碰第二行管的未知数，第二行也压根不碰第一行管的，三个行块的未知数**各自独立**，谁也不用管谁。
再强调一次「**第一行管 u、第二行管 v**」——学生最爱在这里串行，一写上黑板就错位，作业和考试全栽在这一行。前面那个分母一乘一移项，对这 12 个数全是**线性**的，这才是 Linear 的由来，一个绝对值都没有。所以 DLT 里那个 L 不是随口起的名字，它说的就是「最后落到一个线性方程组上」。
大家下课可以自己数一遍：**六个点、十二行**，正好和 12 个未知数打平。再补一句读法，A 乘 p 等于 0 这个式子**右边是零**不是某个观测值，这一点很奇怪，下一页我们就来解释它为什么长这样。可能被追问为什么中间要补零——答：三个行块的未知数各自独立。别急着问解存在不存在，那是下一页的事。 -->

---

<!-- layout: formula -->

## 3.1　尺度不变性 → 约束优化 → 最小右奇异向量

$$
\begin{aligned}
&\boldsymbol p^{\star}=\arg\min_{\boldsymbol p\in\mathbb{R}^{12}}\ \|A\boldsymbol p\|_2^2\qquad\text{s.t.}\quad\|\boldsymbol p\|_2^2=1 \tag{3-3}\\
&L(\boldsymbol p,\lambda)=\boldsymbol p^{\top}A^{\top}A\boldsymbol p-\lambda(\boldsymbol p^{\top}\boldsymbol p-1)
\end{aligned}
$$

$$
\begin{aligned}
\frac{\partial L}{\partial\boldsymbol p}&=2A^{\top}A\boldsymbol p-2\lambda\boldsymbol p=\boldsymbol 0\quad\Longrightarrow\quad A^{\top}A\boldsymbol p=\lambda\boldsymbol p\\
\|A\boldsymbol p\|_2^2&=\boldsymbol p^{\top}A^{\top}A\boldsymbol p=\boldsymbol p^{\top}(\lambda\boldsymbol p)=\lambda
\end{aligned}
$$

$$
A=U\Sigma V^{\top},\qquad \boldsymbol p^{\star}=\boldsymbol v_{\min}
$$

- $\alpha\boldsymbol p$ 也是解——像素观测不随 $P$ 整体缩放而变，这就是**尺度不变性**；解是一条过原点的直线，只能人为固定尺度
- **几何直觉**：$A^{\top}A$ 作用在 $\boldsymbol p$ 上只缩放长度、不改变方向；要找的 $\boldsymbol p$ 就是它的**特征向量**
- 代回目标函数，目标值恰好等于 $\lambda$；要让误差最小，就取**最小特征值** $\lambda_{\min}$ 对应的特征向量，也就是**最小右奇异向量**
- **至少 6 点**：每点出 2 个方程；$\boldsymbol p$ 12 个未知数但尺度自由，实为 11 个自由度，需 12 个方程，且这 6 点不能共面（补充）

<!-- 备注: 这一页是全段最密的，语速再慢一点，分三块：**为什么解不唯一**、**怎么加约束**、最后**怎么用 SVD 算**。
首先，为什么不能直接解 $A\boldsymbol p=\boldsymbol 0$？因为存在**尺度不变性**。把 $\boldsymbol p$ 乘以任何数 $k$，投影结果一样，所以解是一根过原点的直线。现实中数据有噪声，$A$ 行数远大于列数，不可能完美 $A\boldsymbol p=\boldsymbol 0$，只能求 $A\boldsymbol p$ 误差最小。
但纯求误差最小，计算机会给你 $\boldsymbol p=\boldsymbol 0$ 的**全零解**，毫无意义。所以人为规定向量长度等于 1，变成**带约束优化**。
用**拉格朗日乘子法**构造 $L(\boldsymbol p,\lambda)=\boldsymbol p^{\top}A^{\top}A\boldsymbol p-\lambda(\boldsymbol p^{\top}\boldsymbol p-1)$。对 $\boldsymbol p$ 求导，得 $2A^{\top}A\boldsymbol p-2\lambda\boldsymbol p=\boldsymbol 0$，整理得 $A^{\top}A\boldsymbol p=\lambda\boldsymbol p$。
看，这就是**特征值方程**。几何意义是：$A^{\top}A$ 作用在 $\boldsymbol p$ 上只改长度、不改方向。我们要找的 $\boldsymbol p$ 就是 $A^{\top}A$ 的**特征向量**。
代回目标函数：$\|A\boldsymbol p\|^2=\boldsymbol p^{\top}A^{\top}A\boldsymbol p=\lambda\boldsymbol p^{\top}\boldsymbol p$。因为长度规定为 1，所以目标值恰好等于 $\lambda$。要让误差最小，就选**最小特征值** $\lambda_{\min}$ 对应的特征向量。
工程上千万别真算 $A^{\top}A$ 的特征值，因为矩阵相乘会**平方条件数**、损失精度。直接对 $A$ 做 **SVD**，$V$ 的最后一列就是最小奇异值对应的右奇异向量，也就是 $\boldsymbol p$。代码里 `Vt[-1, :]` 一行搞定。
对 $A=U\Sigma V^{\top}$，有 $A^{\top}A=V\Sigma^{\top}\Sigma V^{\top}$，所以 $(A^{\top}A)V=V(\Sigma^{\top}\Sigma)$。这说明 $V$ 的列就是 $A^{\top}A$ 的**特征向量**，奇异值平方就是特征值。$\Sigma$ 从大到小排，所以 $V$ 最后一列天然就是最小特征值对应的特征向量。数学等价，但**计算精度天差地别**。
再看第三条：每点出 2 个方程，$\boldsymbol p$ 有 12 个未知数但尺度自由，实为 11 个自由度——把 12 减 1 等于 11 念出来——因此至少要 12 个方程，也就是 6 个点；而且这 6 个点不能全落在同一个平面上，共面时零空间不止一维，解出来的 $P$ 不唯一。可能被追问超定怎么办——答：点多于 6 个，最小奇异向量给的就是总体最小二乘意义下的最优解。 -->