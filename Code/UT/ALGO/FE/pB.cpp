// 
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    string s;
    cin>>s;
    int len = s.length();
    int ans = 0;
    int k = 1;
    for(int i=len-1;i>=0;i-=3){
        int cul = 0;
        if(i-2 >= 0)cul += (s[i-2]-'0')* 100;
        if(i-1 >= 0) cul += (s[i-1]-'0')*10;
        if(i >= 0)cul += s[i]-'0';
        ans += (k * cul);
        k = -k;//cout<<cul<<" ";
    }
    cout<<abs(ans)<<" "<<(ans % 13 == 0 ? "YES" : "NO")<<endl;
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    cin>>t;
    while(t--)solve();
    return 0;
}