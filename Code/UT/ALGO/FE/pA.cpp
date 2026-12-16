// 
#include<bits/stdc++.h>
using namespace std;
#define int long long

void solve(){
    int a, b;
    map<int, int>mp;
    while(cin>>a>>b){
        cout<<a<<" "<<b<<" ";
        if(a>b)swap(a, b);
        int ans = 0;
        int cnt = 0;
        auto f = [&](auto &self, int i) -> void{
            if(i == 1)return;
            cnt++;
            if(i & 1)self(self, 3 * i + 1);
            else self(self, i>>1);
        };
        for(int i=a;i<=b;i++){
            if(mp.find(i) != mp.end()){
                ans = max(ans, mp[i]);
            }
            else{
                cnt = 0;
                f(f, i);
                ans = max(ans, cnt);
            }
        }
        cout<<ans+1<<endl;
    }
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    //cin>>t;
    while(t--)solve();
    return 0;
}