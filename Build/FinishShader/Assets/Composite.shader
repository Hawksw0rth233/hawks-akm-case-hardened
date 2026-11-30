Shader "Hidden/Hawks/CaseHardenedComposite"
{
    Properties { _MainTex ("Original alpha", 2D) = "white" {} }
    SubShader {
        Cull Off ZWrite Off ZTest Always
        Pass {
            CGPROGRAM
            #pragma target 3.0
            #pragma vertex vert_img
            #pragma fragment frag
            #include "UnityCG.cginc"
            sampler2D _MainTex;
            sampler2D _Pattern;
            float4 _PatternWindow;
            float4 frag(v2f_img i) : SV_Target {
                float3 rgb = tex2Dlod(_Pattern, float4(i.uv * _PatternWindow.z + _PatternWindow.xy, 0, 0)).rgb;
                return float4(rgb, tex2D(_MainTex, i.uv).a);
            }
            ENDCG
        }
    }
}
