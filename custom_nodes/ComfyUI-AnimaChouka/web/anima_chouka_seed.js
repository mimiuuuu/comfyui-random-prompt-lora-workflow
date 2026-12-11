import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "AnimaChouka.RandomSeed",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "AnimaChouka") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const r = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;

            const seedWidget = this.widgets?.find(w => w.name === "seed");

            // 加一个显眼的随机按钮
            this.addWidget("button", "🎲 刷新随机种子", null, () => {
                const v = Math.floor(Math.random() * 0x7FFFFFFF);
                if (seedWidget) {
                    seedWidget.value = v;
                    if (seedWidget.callback) seedWidget.callback(v);
                }
                // 同时把 KSampler 之类下游的 seed 也一起换掉（如果同名 widget 存在）
                this.setDirtyCanvas(true, true);
                console.log("[AnimaChouka] new seed =", v);
            }, { serialize: false });

            return r;
        };
    },
});
