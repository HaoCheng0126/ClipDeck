"""Local Studio prompt interpretation. No network or browser actions.

Only a complete, exact match may be a confirmation of the reviewed post.
Text classification, including the fallback similarity model, can only
explain why the human should look at an unfamiliar dialog.
"""

import re
from collections import Counter
from math import sqrt

FACE_NOTICE = "TikTok 正在征求人脸和声音信息的使用授权"
SECURITY = "TikTok 要求完成安全验证"
RIGHTS = "TikTok 要求确认音乐使用权或版权声明"
COPYRIGHT = "TikTok 显示了音乐或版权提示"
CONSENT = "TikTok 要求确认授权或条款"
AUDIENCE = "TikTok 提示可见范围或隐私设置发生变化"
PENDING = "TikTok 还在检查音乐或内容"
DRAFT = "TikTok 发现未完成的编辑，需先核对草稿"
PROMPT = "TikTok 弹出了额外确认窗口"
CHECK_SECONDS = 640
HUMAN_SECONDS = 900

# Checks can be displayed on the page or in a confirmation after Post.
# Never interpret the word "copyright" alone as a running check.
PROGRESS = re.compile(
    r"\b(?:checks?|checking|scanning|copyright scan)(?: (?:is|are))? (?:still )?(?:in progress|ongoing|running|underway|pending|not (?:yet )?(?:completed?|finished)|haven['’]t (?:finished|completed)|hasn['’]t (?:finished|completed))\b"
    r"|\b(?:still (?:being )?check(?:ed|ing)|being checked for|checking (?:for |your |the |this )?(?:copyright|music|audio|video|post|content)|running (?:copyright |content |audio )?checks?)\b"
    r"|\b(?:checking|scanning)(?:\s*[.…]{1,3}|\s+\d{1,3}\s*%|\s*$)"
    r"|\bbefore (?:the |your )?(?:(?:music|content|copyright|audio) ){0,3}checks? (?:is |are )?(?:complete|finished?|finishes|ends)\b"
    r"|正在(?:进行|進行|为你|為你)?(?:音[乐樂]|音[频頻]|[内內]容|版[权權]|作品|[视視][频頻]|的|和|及|与|與|或|、){0,8}(?:[检檢]查|[检檢][测測]|[扫掃]描)"
    r"|(?:[检檢]查|[检檢][测測]|[扫掃]描)(?:中|尚未完成|[还還]未完成|正在[进進]行)",
    re.IGNORECASE,
)
SENSITIVE = re.compile(
    r"\b(?:copyright|music usage|licen[cs]e|permission|agree|consent|authorize|collect|privacy|terms|verification|identity|verify|security|captcha|disclosure|warning|violation|rights?|face[s]?|voice[s]?|biometric|allow|accept)\b"
    r"|版[权權]|[授许許]权|授權|同意|接受|[隐隱]私|[验驗][证證]|人[脸臉]|[声聲]音|[条條]款|[声聲]明|[风風][险險]|[违違][规規]",
    re.IGNORECASE,
)
GUARDS = (
    (
        r"faces? and voices?|facial (?:data|information)|biometric|(?:人[脸臉]|[脸臉]部|面部).{0,12}[声聲]音",
        FACE_NOTICE,
    ),
    (
        r"security check|verify (?:you|that you|your identity)|complete the verification|captcha|verification code|安全[验驗][证證]|完成[验驗][证證]|[验驗][证證][码碼]|滑[块塊]",
        SECURITY,
    ),
    (
        r"music usage confirmation|music usage rights?|music confirmation|sound usage confirmation|copyright declaration|(?:confirm|agree|certify|acknowledge|accept|declare|permission|licen[cs]e)[^.!?。？！]{0,160}(?:music|copyright|rights?|audio|sound)|(?:music|copyright|audio|sound)[^.!?。？！]{0,160}(?:agree|own the rights|permission|licensed|licen[cs]e)|(?:音[乐樂]|版[权權]).{0,32}(?:[声聲]明|授[权權]|使用[权權]|[确確][认認])|(?:同意|[确確][认認]).{0,32}(?:音[乐樂]|版[权權])",
        RIGHTS,
    ),
    (
        r"\b(?:agree|consent|authorize|allow access|accept terms|terms of (?:use|service)|data collection|collect and use)\b|授权|授權|同意|[条條]款|收集.{0,12}使用",
        CONSENT,
    ),
    (
        r"privacy settings?|change (?:your |the )?(?:audience|visibility)|make (?:your |this )?(?:video |post )?public|[隐隱]私[设設]置|更改可[见見][范範][围圍]|改[为為]公[开開]",
        AUDIENCE,
    ),
    (
        r"community guidelines|violat(?:ion|es)|社区自律公约|社区准则",
        "TikTok 显示了社区规则提示",
    ),
    (
        r"too many (?:requests|posts|uploads|attempts)|posting too (?:fast|frequently)|发布过于频繁|操作太频繁",
        "TikTok 提示操作过于频繁",
    ),
    (
        r"continue editing|resume (?:your )?(?:editing|upload)|unfinished (?:upload|post|edit)|discard (?:the |this |your )?(?:draft|changes)|继续编辑|尚未完成的编辑|放弃草稿",
        DRAFT,
    ),
    (r"re.upload this file|重新上传此文件|重新上傳此檔案", "TikTok 要求重新上传文件"),
    (
        r"network error|connection failed|internet connection|网络错误|网络异常",
        "TikTok 提示网络连接异常",
    ),
    (
        r"couldn.t (?:post|upload)|unable to (?:post|upload)|failed to (?:post|upload)|(?:post|upload)(?:ing)? failed|can.t (?:post|upload)|发布失败|无法发布|上传失败",
        "TikTok 提示发布或上传失败",
    ),
    (
        r"something went wrong|try again later|出了点问题|稍后再试",
        "TikTok 报错并提示稍后再试",
    ),
    (
        r"(?<!checking for )copyright (?:issue|warning|infringement|claim|violation)|may be muted|rights holder|版权问题|侵权|静音",
        COPYRIGHT,
    ),
)
COPY = re.compile(r"copyright|music usage|版[权權]|音[乐樂]使用", re.IGNORECASE)


def normalized(text):
    return " ".join(text.split())


# A completed check is useful only if it *also* explicitly says no issue.
# Even then, all remaining text and controls must match the normal confirmation.
PASSED = re.compile(
    r"^(?:(?:music copyright|copyright|content|video) checks? (?:is |are )?(?:complete|completed|finished)[.,!]\s*no issues (?:found|detected)[.!]?"
    r"|(?:音乐版权|版权|内容|视频)检查已完成[，。]未发现问题[。！]?)\s*",
    re.IGNORECASE,
)


def reason(text):
    text = PASSED.sub("", normalized(text))
    for pattern, hint in GUARDS:
        if re.search(pattern, text, re.IGNORECASE):
            return hint
    if PROGRESS.search(text):
        return PENDING
    if COPY.search(text):
        return COPYRIGHT
    return ""


# Offline 1-nearest-neighbour classifier over character trigrams. This
# classifier is advisory only. Abstain on weak matches and near ties.
_EXAMPLES = {
    "可能与音频使用权有关": (
        "you must own the necessary licenses for this soundtrack",
        "make sure you are allowed to use this song in your video",
        "the sound in your clip might be removed",
        "请确保你拥有这段配乐的相关许可",
        "你的视频中的声音可能会被移除",
    ),
    "可能需要本人验证": (
        "show us you are a real person",
        "drag the puzzle piece into place",
        "confirm it's you before continuing",
        "请拖动拼图完成操作",
        "请证明你是真人",
    ),
    "可能涉及个人信息": (
        "let us use information about you to improve your experience",
        "we would like to process your personal information",
        "让我们使用你的个人信息来改善体验",
        "我们将处理你的个人资料",
    ),
    "可能需要补充内容声明": (
        "do you promote a brand product or service",
        "is this content made with artificial intelligence",
        "tell viewers if your video is ai generated",
        "你的视频是否包含人工智能生成的内容",
        "你是否在推广品牌商品或服务",
    ),
}


def _features(s):
    text = re.sub(r"[^\w]+", " ", s.casefold()).strip()
    features = Counter(text[i : i + 3] for i in range(len(text) - 2))
    norm = sqrt(sum(c * c for c in features.values())) or 1
    return {k: v / norm for k, v in features.items()}


_MODEL = {
    label: [_features(example) for example in examples]
    for label, examples in _EXAMPLES.items()
}


def suggest(text):
    sample = _features(text[:480])
    if len(sample) < 5:
        return ""
    scores = sorted(
        (max(sum(sample.get(k, 0) * v for k, v in ref.items()) for ref in refs), label)
        for label, refs in _MODEL.items()
    )
    best, label = scores[-1]
    return label if best >= 0.56 and best - scores[-2][0] >= 0.15 else ""


# Validate entire visible text and the unambiguous, scoped set of controls.
# Text matching never authorizes a click on Continue, Accept, Post anyway,
# a change in audience, a scheduling choice or an unchecked disclosure.
POST_BUTTON = re.compile(
    r"^(?:post(?: now)?|publish now|confirm|(?:立即|确认|确定)?发布|(?:立即|確認|確定)?發佈)$",
    re.IGNORECASE,
)
CANCEL = re.compile(r"^(?:cancel|go back|取消|返回)$", re.IGNORECASE)
QUESTION = re.compile(
    r"^(?:(?:are you sure you want to )?(?:post|publish)(?: (?:this |the )?(?:video|post))?(?: now)?|confirm (?:post|posting|publication)|(?:确认|确定|是否|确定要|确认要)(?:立即)?发布(?:这条视频|该视频|此视频|这条作品)?(?:吗)?|(?:確認|確定|是否)(?:立即)?發佈(?:這部影片|這則貼文)?(?:嗎)?)[?.？。!]?$",
    re.IGNORECASE,
)
AUDIENCES = {
    "only_you": (
        "only you can (?:see|view) (?:this |your )(?:video|post)",
        r"仅自己可见|只有你(?:可以|能)(?:看到|查看)(?:这条视频|此视频)",
        "only you",
    ),
    "followers": (
        "only (?:your )?followers can (?:see|view) (?:this |your )(?:video|post)",
        r"(?:仅)?粉[丝絲]可[见見]",
        "(?:your )?followers",
    ),
    "friends": (
        "only (?:your )?friends can (?:see|view) (?:this |your )(?:video|post)",
        r"(?:仅)?好友可见",
        "(?:your )?friends",
    ),
    "everyone": (
        "everyone can (?:see|view) (?:this |your )(?:video|post)",
        r"所有人可见",
        "everyone",
    ),
}


def audience_phrase(visibility):
    english, chinese, who = AUDIENCES[visibility]
    return rf"(?:{english}|{chinese}|(?:your |this )(?:video|post) will be visible to {who})[.。!]?"


def conflicting_audience(text, visibility):
    if visibility not in AUDIENCES:
        return False
    return any(
        scope != visibility
        and re.search(audience_phrase(scope), normalized(text), re.IGNORECASE)
        for scope in AUDIENCES
    )


def plain_confirmation(body, labels, visibility):
    if visibility not in AUDIENCES or not 1 <= len(labels) <= 2:
        return False
    labels = [normalized(x) for x in labels]
    sends = [label for label in labels if POST_BUTTON.fullmatch(label)]
    if (
        len(sends) != 1
        or sum(bool(CANCEL.fullmatch(x)) for x in labels) != len(labels) - 1
    ):
        return False
    question = PASSED.sub("", normalized(body))
    if not question:
        # Only the legacy, unambiguous "Post now" CTA can stand alone.
        return sends[0].casefold() in {"post now", "立即发布", "立即發佈"}
    audience = audience_phrase(visibility)
    question = re.sub(
        rf"(?:\s+|(?<=[？。])){audience}$", "", question, flags=re.IGNORECASE
    ).strip()
    return bool(QUESTION.fullmatch(question))


def preview(text, hint):
    """A short, local-only snippet. Omit identity checks and private values."""
    if hint in (SECURITY, FACE_NOTICE) or not text or len(text) > 700:
        return ""
    if re.search(
        r"@|(?:https?|file)://|www\.|[/\\]|(?:\d[ \-.]*){4}|[a-z0-9_-]{32,}|password|passcode|verification|验证码|密[码碼]|[\u202a-\u202e\u2066-\u2069]",
        text,
        re.IGNORECASE,
    ):
        return ""
    text = normalized(text)
    return text if len(text) <= 210 else text[:207] + "…"
