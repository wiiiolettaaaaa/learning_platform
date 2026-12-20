"""Граф знань: теми та залежності між ними."""
import json
from pathlib import Path


class KnowledgeGraph:
    def __init__(self, topics: dict):
        # topics: {id: {"title": str, "prerequisites": [id, ...]}}
        self.topics = topics

    @classmethod
    def from_json(cls, path):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def validate(self):
        """Перевіряє граф: існують усі передумови, немає самопосилань і циклів. Кидає ValueError з поясненням."""
        for topic, data in self.topics.items():
            if "title" not in data:
                raise ValueError(f"У теми «{topic}» немає назви")
            for pre in data.get("prerequisites", []):
                if pre == topic:
                    raise ValueError(f"Тема «{topic}» є власною передумовою")
                if pre not in self.topics:
                    raise ValueError(f"Передумова «{pre}» теми «{topic}» не існує")
        state, stack = {}, []   # 1 = у обробці, 2 = завершено

        def visit(node):
            state[node] = 1
            stack.append(node)
            for pre in self.prerequisites(node):
                if state.get(pre) == 1:
                    cycle = stack[stack.index(pre):] + [pre]
                    raise ValueError("Цикл у графі залежностей: " + " → ".join(cycle))
                if pre not in state:
                    visit(pre)
            stack.pop()
            state[node] = 2

        for topic in self.topics:
            if topic not in state:
                visit(topic)

    def prerequisites(self, topic_id):
        return self.topics[topic_id].get("prerequisites", [])

    def title(self, topic_id):
        return self.topics[topic_id]["title"]
