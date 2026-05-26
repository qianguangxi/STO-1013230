import json
from typing import Dict, List, Any, Callable
from dataclasses import dataclass


@dataclass
class FunctionTool:
    name: str
    description: str
    function: Callable


class SimpleAgent:
    def __init__(self, name: str = "SimpleAgent"):
        self.name = name
        self.tools: Dict[str, FunctionTool] = {}
        self.conversation_history: List[Dict[str, Any]] = []
    
    def register_tool(self, name: str, description: str, function: Callable):
        self.tools[name] = FunctionTool(name, description, function)
        print(f"✓ 工具已注册: {name}")
    
    def get_tools_schema(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description
            }
            for tool in self.tools.values()
        ]
    
    def process_message(self, user_message: str) -> str:
        self.conversation_history.append({"role": "user", "content": user_message})
        
        print(f"\n{'='*60}")
        print(f"用户消息: {user_message}")
        print(f"{'='*60}")
        
        response = self._analyze_and_respond(user_message)
        
        self.conversation_history.append({"role": "assistant", "content": response})
        return response
    
    def _analyze_and_respond(self, message: str) -> str:
        message_lower = message.lower()
        
        for tool_name, tool in self.tools.items():
            if tool_name in message_lower or tool.description.lower() in message_lower:
                print(f"🔧 检测到需要调用工具: {tool_name}")
                try:
                    result = tool.function()
                    print(f"✅ 工具执行结果: {result}")
                    return f"我调用了 {tool_name} 工具，结果是: {result}"
                except Exception as e:
                    return f"调用 {tool_name} 工具时出错: {str(e)}"
        
        return "我没有找到合适的工具来处理这个请求。"
    
    def show_conversation(self):
        print(f"\n{'='*60}")
        print("对话历史:")
        print(f"{'='*60}")
        for msg in self.conversation_history:
            print(f"{msg['role'].upper()}: {msg['content']}")


def main():
    agent = SimpleAgent("我的第一个AI Agent")
    
    def get_weather():
        return "今天天气晴朗，温度 25°C"
    
    def get_time():
        from datetime import datetime
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def calculate():
        return "2 + 2 = 4"
    
    agent.register_tool(
        name="get_weather",
        description="获取当前天气信息",
        function=get_weather
    )
    
    agent.register_tool(
        name="get_time",
        description="获取当前时间",
        function=get_time
    )
    
    agent.register_tool(
        name="calculate",
        description="进行简单的数学计算",
        function=calculate
    )
    
    print(f"\n可用的工具:")
    print(json.dumps(agent.get_tools_schema(), indent=2, ensure_ascii=False))
    
    print("\n" + "="*60)
    print("开始对话 (输入 'quit' 退出)")
    print("="*60)
    
    while True:
        user_input = input("\n你: ")
        if user_input.lower() in ['quit', 'exit', '退出']:
            break
        
        response = agent.process_message(user_input)
        print(f"\nAgent: {response}")
    
    agent.show_conversation()


if __name__ == "__main__":
    main()
