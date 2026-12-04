// FlyVTuberBridge.cs — Playground do Warudo: liga o "cérebro da mosca" a QUALQUER personagem.
//
// Instalado automaticamente por tools/warudo_setup.py em
//   Warudo_Data/StreamingAssets/Playground/FlyVTuberBridge.cs  (o Warudo compila sozinho).
// O setup também coloca o node "FlyVTuber Brain Link" num blueprint da cena.
//
// Protocolo (JSON, ws://127.0.0.1:18989):
//   {"type":"hello"}                                    → {"type":"status",...}
//   {"type":"apply","id":n,"emotion":"happy","candidates":["Joy",...],
//    "gesture":"nod","gesture_expr":["Wink"],"steer":-1..1,"wing":0..1,"energy":0..1}
//                                                       → {"type":"applied","id":n,"expression":"Joy",...}
//   {"type":"set_expression","name":"Joy"}              → {"type":"applied",...}  (malha fechada)
//   BrainCommand cru (tem "emotion")                    → tratado como apply genérico
// Movimento: procedural em ossos humanoides (cabeça, peito, braços), em eixos do corpo,
// aplicado em Application.onBeforeRender (depois de animação/tracking) — vale p/ qualquer humanoide.
// Contínuo por construção: cada gesto tem um peso que entra/sai suave (vários se misturam),
// osciladores com fase acumulada (mudar a velocidade não dá salto), pose final passa por mola
// amortecida, e no repouso há respiração + leve deriva da cabeça. Sem comando por 1,5 s → repouso.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using Newtonsoft.Json.Linq;
using UnityEngine;
using Warudo.Core;
using Warudo.Core.Attributes;
using Warudo.Core.Graphs;
using Warudo.Plugins.Core.Assets.Character;
using WebSocketSharp.Server;
using WSS = WebSocketSharp;

namespace FlyVTuberPlayground {

    internal static class BrainLinkServer {
        public const int Port = 18989;
        public const string Version = "3.2";
        private static WebSocketServer server;
        public static readonly ConcurrentQueue<string> Inbox = new ConcurrentQueue<string>();
        public static string LastError;

        public static bool Running => server != null && server.IsListening;

        public static void EnsureStarted() {
            if (Running) return;
            try {
                server = new WebSocketServer(IPAddress.Loopback, Port);
                server.AddWebSocketService<Service>("/");
                server.Start();
                LastError = null;
                Debug.Log("[FlyVTuber] Brain Link ouvindo em ws://127.0.0.1:" + Port);
            } catch (Exception e) {
                LastError = e.Message;
                server = null;
                Debug.LogError("[FlyVTuber] falha ao abrir porta " + Port + ": " + e.Message);
            }
        }

        public static void Stop() {
            if (server == null) return;
            try { server.Stop(); } catch { }
            server = null;
        }

        public static void Send(JObject msg) {
            try { server?.WebSocketServices["/"].Sessions.Broadcast(msg.ToString(Newtonsoft.Json.Formatting.None)); }
            catch (Exception e) { Debug.LogWarning("[FlyVTuber] envio falhou: " + e.Message); }
        }

        public class Service : WebSocketBehavior {
            protected override void OnMessage(WSS.MessageEventArgs e) {
                if (!string.IsNullOrEmpty(e.Data)) Inbox.Enqueue(e.Data);
            }
        }
    }

    [NodeType(Id = "flyvtuber.bridge.v2", Title = "FlyVTuber Brain Link", Category = "FlyVTuber")]
    public class FlyVTuberBridgeNode : Node {

        [DataInput] public CharacterAsset Character;

        [Markdown(order: -1000), HiddenIf(nameof(NoStatus))]
        public string Status;
        private bool NoStatus() => Status == null;

        // ---- estado do comando atual ----
        private string curExpr = "";
        private string gesture = "none";
        private float steer, wing, energy = 0.5f;
        private float lastCmdAt = -10f;
        private float t;
        private int applied;
        private readonly Dictionary<HumanBodyBones, Quaternion> lastSet = new Dictionary<HumanBodyBones, Quaternion>();
        private readonly Dictionary<HumanBodyBones, Quaternion> lastBase = new Dictionary<HumanBodyBones, Quaternion>();

        protected override void OnCreate() {
            base.OnCreate();
            BrainLinkServer.EnsureStarted();
            Application.onBeforeRender += ApplyBones;
            SetStatus(BrainLinkServer.Running ? "Aguardando cérebro em :" + BrainLinkServer.Port
                                              : "ERRO porta " + BrainLinkServer.Port + ": " + BrainLinkServer.LastError);
        }

        protected override void OnDestroy() {
            Application.onBeforeRender -= ApplyBones;
            BrainLinkServer.Stop();
            base.OnDestroy();
        }

        public override void OnUpdate() {
            base.OnUpdate();
            if (!BrainLinkServer.Running) BrainLinkServer.EnsureStarted();
            if (Character == null) Character = FindCharacter();
            EnsureVrmExpressions();
            int n = 0;
            while (n++ < 64 && BrainLinkServer.Inbox.TryDequeue(out var txt)) {
                try { Handle(JObject.Parse(txt)); }
                catch (Exception e) { SetStatus("erro: " + e.Message); }
            }
            float dt = Time.deltaTime;
            t += dt;
            if (hasPending && Character != null && t - exprSince >= Hold) { hasPending = false; SetExpression(pendingExpr); }
        }

        // ---------------- mensagens ----------------
        private void Handle(JObject o) {
            var type = (string)o["type"] ?? (o["emotion"] != null ? "brain" : "");
            switch (type) {
                case "hello":
                    BrainLinkServer.Send(StatusMsg());
                    break;
                case "set_expression":
                    Reply(o, ApplyExpression(new List<string> { (string)o["name"] ?? "" }, force: true));
                    break;
                case "active":
                    BrainLinkServer.Send(new JObject { ["type"] = "active", ["id"] = o["id"],
                        ["active"] = new JArray(ActiveEmotions().ToArray()), ["current"] = curExpr });
                    break;
                case "debug":
                    BrainLinkServer.Send(DebugMsg(o));
                    break;
                case "exit_all":
                    if (Character != null) { ClearOthers(""); curExpr = ""; exprSince = t; hasPending = false; }
                    Reply(o, null);
                    break;
                case "apply":
                case "brain": {
                    var cands = ToList(o["candidates"]);
                    var emo = (string)o["emotion"] ?? "neutral";
                    if (cands.Count == 0 && o["candidates"] == null) cands = DefaultCandidates(emo);
                    var g = (string)o["gesture"] ?? "none";
                    bool force = o["force"] != null && (bool)o["force"];   // autoteste/galeria: sem HOLD
                    var gx = ToList(o["gesture_expr"]);
                    bool keep = o["keep_expression"] != null && (bool)o["keep_expression"];   // calibração
                    string expr = keep ? (curExpr == "" ? null : curExpr) : gx.Count > 0 && Character != null && gx.Any(Character.HasExpression)
                        ? ApplyExpression(gx, force) : ApplyExpression(cands, force);
                    if (g != gesture) gestureSince = t;
                    gesture = g;
                    steer = Mathf.Clamp(o["steer"] != null ? (float)o["steer"]
                                        : o["steer_direction"] != null ? ((int)o["steer_direction"] - 2) / 2f : 0f, -1f, 1f);
                    wing = Mathf.Clamp01(o["wing"] != null ? (float)o["wing"] : o["wing_beat_intensity"] != null ? (float)o["wing_beat_intensity"] : 0f);
                    energy = Mathf.Clamp01(o["energy"] != null ? (float)o["energy"] : 0.5f);
                    lastCmdAt = t;
                    Reply(o, expr);
                    break;
                }
            }
        }

        private static List<string> ToList(JToken tok) =>
            tok is JArray a ? a.Select(x => (string)x).Where(x => !string.IsNullOrEmpty(x)).ToList() : new List<string>();

        private static List<string> DefaultCandidates(string emotion) {
            switch (emotion) {
                case "happy": return new List<string> { "Joy", "Happy", "Fun" };
                case "sad": return new List<string> { "Sorrow", "Sad", "Cry" };
                case "confused": return new List<string> { "Confused" };
                case "excited": return new List<string> { "Fun", "Joy" };
                case "surprised": return new List<string> { "Surprised" };
                case "confident": return new List<string> { "Fun", "Joy" };
                default: return new List<string>();   // neutro/pensando = rosto padrão
            }
        }

        // Expressão: só UMA emoção ativa por vez, nunca empilha.
        //  - neutro / sem candidato → rosto padrão (nenhuma expressão de emoção);
        //  - sai só das expressões de emoção (roupa/acessório No*/Hide* ficam como estão);
        //  - nome exato (sem "contém": "O" casava com "NoCoat");
        //  - segura cada expressão HOLD s para não piscar entre emoções (histerese).
        private const float Hold = 0.8f;
        private float exprSince = -10f;
        private string pendingExpr;          // pedido que chegou dentro do HOLD
        private bool hasPending;
        private static readonly System.Text.RegularExpressions.Regex NotEmotion =
            new System.Text.RegularExpressions.Regex(@"^(No|Hide|Show|Toggle)[A-Z_ ]|^(no)(coat|hat|wings|shoes|tail|bandaid)",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase);

        private string ApplyExpression(List<string> candidates, bool force = false) {
            if (Character == null) return null;
            string pick = candidates.Where(c => !string.IsNullOrEmpty(c) && !NotEmotion.IsMatch(c))
                                    .FirstOrDefault(Character.HasExpression) ?? "";
            if (!force && pick != curExpr && t - exprSince < Hold) {
                pendingExpr = pick; hasPending = true;      // aplica quando o HOLD acabar
                return curExpr == "" ? null : curExpr;
            }
            hasPending = false;
            SetExpression(pick);
            return pick == "" ? null : pick;
        }

        private void SetExpression(string pick) {
            if (pick == curExpr && (pick == "" || Character.IsExpressionActive(pick))) { ClearOthers(pick); return; }
            ClearOthers(pick);
            if (pick != "") Character.EnterExpression(pick, false);
            curExpr = pick;
            exprSince = t;
        }

        private IEnumerable<string> ActiveEmotions() {
            if (Character == null) return Enumerable.Empty<string>();
            return (Character.ExpressionNames ?? Enumerable.Empty<string>())
                .Where(n => !NotEmotion.IsMatch(n) && SafeActive(n)).ToList();
        }

        private bool SafeActive(string n) { try { return Character.IsExpressionActive(n); } catch { return false; } }

        // sai de toda expressão de emoção ativa exceto `keep` (inclui restos de outras fontes)
        private void ClearOthers(string keep) {
            foreach (var n in Character.ExpressionNames?.ToList() ?? new List<string>()) {
                if (n == keep || NotEmotion.IsMatch(n)) continue;
                try { if (Character.IsExpressionActive(n)) Character.ExitExpression(n); } catch { }
            }
        }

        private void Reply(JObject req, string expr) {
            applied++;
            BrainLinkServer.Send(new JObject {
                ["type"] = "applied", ["id"] = req["id"], ["expression"] = expr,
                ["gesture"] = gesture, ["character"] = CharName(),
                ["active"] = new JArray(ActiveEmotions().ToArray()),   // p/ teste: nunca > 1
            });
            SetStatus("Personagem: " + (CharName() ?? "nenhum") +
                      "\nExpressão: " + (expr ?? "-") + " · gesto: " + gesture + " · comandos: " + applied);
        }

        // estado cru do rosto: blendshapes ≠ 0 e objetos (overlays de lágrima/olho) ligados
        private JObject DebugMsg(JObject req) {
            var res = new JObject { ["type"] = "debug", ["id"] = req["id"] };
            var anim = Character?.Animator;
            if (anim == null) return res;
            var meshes = new JArray();
            foreach (var r in anim.GetComponentsInChildren<SkinnedMeshRenderer>(true)) {
                var bs = new JObject();
                var m = r.sharedMesh;
                if (m != null) for (int i = 0; i < m.blendShapeCount; i++) {
                    float w = r.GetBlendShapeWeight(i);
                    if (Mathf.Abs(w) > 0.5f) bs[m.GetBlendShapeName(i)] = Math.Round(w, 1);
                }
                meshes.Add(new JObject { ["name"] = r.name, ["on"] = r.gameObject.activeInHierarchy && r.enabled, ["bs"] = bs });
            }
            res["meshes"] = meshes;
            res["active"] = new JArray(ActiveEmotions().ToArray());
            return res;
        }

        private JObject StatusMsg() {
            var anim = Character?.Animator;
            return new JObject {
                ["type"] = "status", ["version"] = BrainLinkServer.Version,
                ["character"] = CharName(),
                ["source"] = Character?.Source,
                ["expressions"] = new JArray((Character?.ExpressionNames ?? Enumerable.Empty<string>()).ToArray()),
                ["humanoid"] = anim != null && anim.isHuman,
                ["applied"] = applied,
            };
        }

        // nome do personagem = arquivo da fonte (ex.: Shipilka, Maya); senão o nome do asset
        private string CharName() {
            if (Character == null) return null;
            var src = Character.Source;
            if (!string.IsNullOrEmpty(src)) {
                var file = src.Replace('\\', '/');
                file = file.Substring(file.LastIndexOf('/') + 1);
                int dot = file.LastIndexOf('.');
                if (dot > 0) file = file.Substring(0, dot);
                if (file.Length > 0) return file;
            }
            return Character.Name;
        }

        // VRM novo sem expressões na cena → importa as do próprio VRM (uma vez por fonte)
        private string importedFor;
        private float importAt = -1f;
        private void EnsureVrmExpressions() {
            if (Character == null) return;
            var src = Character.Source ?? "";
            if (src == importedFor || !src.EndsWith(".vrm", StringComparison.OrdinalIgnoreCase)) return;
            if (Character.ExpressionNames != null && Character.ExpressionNames.Any()) { importedFor = src; return; }
            if (Character.Animator == null) return;               // modelo ainda carregando
            if (importAt < 0f) { importAt = t + 1f; return; }      // espera 1 s depois de carregar
            if (t < importAt) return;
            importedFor = src; importAt = -1f;
            try {
                Character.ImportVRMExpressions(false);
                Debug.Log("[FlyVTuber] expressões do VRM importadas: " + string.Join(", ", Character.ExpressionNames ?? Enumerable.Empty<string>()));
                BrainLinkServer.Send(StatusMsg());
            } catch (Exception e) { Debug.LogWarning("[FlyVTuber] import VRM falhou: " + e.Message); }
        }

        private CharacterAsset FindCharacter() {
            try {
                var s = Context.OpenedScene?.GetAssets();
                if (s != null) foreach (var a in s) if (a.Value is CharacterAsset c && c.Active) return c;
            } catch { }
            return null;
        }

        private void SetStatus(string s) {
            if (s == Status) return;
            Status = s;
            BroadcastDataInput(nameof(Status));
        }

        // ---------------- movimento procedural (ossos) ----------------
        private static readonly string[] Gestures =
            { "nod", "shake_head", "look_left", "look_right", "shrug", "celebrate", "wave", "point" };
        private readonly Dictionary<string, float> gw = new Dictionary<string, float>();   // peso de cada gesto 0..1
        private float sSteer, sSteerVel, sWing, sEnergy = 0.3f;
        private float pNod, pShake, pShrug, pWave, pFlap, pBreath;                       // fases (rad)
        private const int NPose = 7;   // peito yaw/pitch, cabeça yaw/pitch/roll, braço esq/dir
        private readonly float[] pose = new float[NPose], poseVel = new float[NPose], target = new float[NPose];
        private int motionFrame = -1;
        private float gestureSince;   // gesto repetido começa forte e assenta (como gente)
        private const float TwoPi = Mathf.PI * 2f;

        private float W(string g) => gw.TryGetValue(g, out var w) ? w : 0f;

        private static float Ease(float cur, float to, float rate, float dt) => cur + (to - cur) * (1f - Mathf.Exp(-dt * rate));

        private void StepMotion() {
            if (motionFrame == Time.frameCount) return;      // uma vez por frame
            motionFrame = Time.frameCount;
            float dt = Mathf.Min(Time.deltaTime, 0.1f);
            if (dt <= 0f) return;                              // pausado: mantém a pose
            bool alive = t - lastCmdAt < 1.5f;                 // cérebro mandando comandos?
            string g = alive ? gesture : "none";
            foreach (var name in Gestures) {
                float to = name == g ? 1f : 0f, w = W(name);
                gw[name] = Ease(w, to, to > w ? 5f : 2.5f, dt);  // entra em ~0,2 s, sai em ~0,4 s
            }
            sSteer = Mathf.SmoothDamp(sSteer, alive ? steer : 0f, ref sSteerVel, 0.3f, Mathf.Infinity, dt);
            sWing = Ease(sWing, alive ? wing : 0f, 4f, dt);
            sEnergy = Ease(sEnergy, alive ? energy : 0.3f, 3f, dt);
            pNod = (pNod + dt * TwoPi * 1.6f) % TwoPi;
            pShake = (pShake + dt * TwoPi * 1.8f) % TwoPi;
            pShrug = (pShrug + dt * TwoPi * 0.8f) % TwoPi;
            pWave = (pWave + dt * TwoPi * 1.5f) % TwoPi;
            pFlap = (pFlap + dt * TwoPi * (1.5f + 3f * sWing)) % TwoPi;
            pBreath = (pBreath + dt * TwoPi * 0.22f) % TwoPi;

            float amp = 0.6f + 0.6f * sEnergy;
            float settle = 0.45f + 0.55f * Mathf.Exp(-(t - gestureSince) / 1.2f);
            float busy = Mathf.Clamp01(W("nod") + W("shake_head") + W("wave") + W("celebrate"));
            // repouso: respiração + deriva lenta (ruído de Perlin) — nunca fica uma estátua
            float breath = Mathf.Sin(pBreath);
            float drift = 1f - 0.6f * busy;
            float chestYaw = sSteer * 10f;
            float chestPitch = 1.2f * breath;
            float headYaw = sSteer * 22f + drift * 5f * (Mathf.PerlinNoise(t * 0.13f, 3.1f) - 0.5f) * 2f;
            float headPitch = -0.8f * breath + drift * 3f * (Mathf.PerlinNoise(7.7f, t * 0.11f) - 0.5f) * 2f;
            float headRoll = drift * 2f * (Mathf.PerlinNoise(t * 0.09f, 12.3f) - 0.5f) * 2f;
            float armL = 0f, armR = 0f;
            // gestos (somados pelos pesos: a troca de um para outro é um crossfade)
            headPitch += W("nod") * 9f * amp * settle * (0.5f - 0.5f * Mathf.Cos(pNod));
            headYaw += W("shake_head") * 14f * amp * settle * Mathf.Sin(pShake);
            headYaw += (W("look_right") - W("look_left")) * 22f;
            headRoll += (W("look_left") - W("look_right")) * 4f;
            headRoll += W("shrug") * 6f * Mathf.Sin(pShrug);
            float shrug = W("shrug") * 14f * (0.5f - 0.5f * Mathf.Cos(pShrug));
            armL += shrug; armR += shrug;
            float cel = W("celebrate") * (65f + 12f * Mathf.Sin(pWave * 2f));
            armL += cel; armR += cel;
            armR += W("wave") * (70f + 15f * Mathf.Sin(pWave)) + W("point") * 55f;
            // asas da mosca → braços batendo (entra aos poucos com a intensidade)
            float flapW = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.12f, 0.4f, sWing));
            if (flapW > 0f) {
                float flap = flapW * sWing * 40f * (0.5f + 0.5f * Mathf.Sin(pFlap));
                armL = Mathf.Max(armL, flap); armR = Mathf.Max(armR, flap);
            }
            target[0] = chestYaw; target[1] = chestPitch;
            target[2] = headYaw; target[3] = headPitch; target[4] = headRoll;
            target[5] = armL; target[6] = armR;
            for (int i = 0; i < NPose; i++)   // mola amortecida: sem degraus mesmo se algo acima pular
                pose[i] = Mathf.SmoothDamp(pose[i], target[i], ref poseVel[i], i >= 5 ? 0.1f : 0.07f, Mathf.Infinity, dt);
        }

        private void ApplyBones() {
            try {
                var anim = Character?.Animator;
                if (anim == null || !anim.isHuman) return;
                StepMotion();
                var root = anim.transform;
                Vector3 up = root.up, right = root.right, fwd = root.forward;
                Offset(anim, HumanBodyBones.Chest, Quaternion.AngleAxis(pose[0], up) * Quaternion.AngleAxis(pose[1], right));
                Offset(anim, HumanBodyBones.Head,
                       Quaternion.AngleAxis(pose[2] - pose[0], up) * Quaternion.AngleAxis(pose[3] - pose[1], right)
                       * Quaternion.AngleAxis(pose[4], fwd));
                Offset(anim, HumanBodyBones.LeftUpperArm, Quaternion.AngleAxis(-pose[5], fwd));
                Offset(anim, HumanBodyBones.RightUpperArm, Quaternion.AngleAxis(pose[6], fwd));
            } catch (Exception e) {
                SetStatus("erro ossos: " + e.Message);
            }
        }

        // Rotação extra em espaço de mundo. Se ninguém reescreveu o osso desde o último frame
        // (animador desligado), parte da base antiga para não acumular.
        private void Offset(Animator anim, HumanBodyBones b, Quaternion worldDelta) {
            var tr = anim.GetBoneTransform(b);
            if (tr == null) return;
            var cur = tr.rotation;
            Quaternion baseRot = lastSet.TryGetValue(b, out var prev) && Quaternion.Angle(prev, cur) < 0.01f
                ? lastBase[b] : cur;
            var target = worldDelta * baseRot;
            tr.rotation = target;
            lastBase[b] = baseRot;
            lastSet[b] = target;
        }
    }
}
