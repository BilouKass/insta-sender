"""Transport : l'API GeeLark, le lien ADB et l'appareil qu'ils composent.

C'est la seule couche qui parle au reseau. Elle ne decide rien : elle allume,
eteint, pousse, tire, execute, et compte les minutes. Tout ce qui ressemble a une
decision vit au-dessus, dans l'action et le scenario.
"""
